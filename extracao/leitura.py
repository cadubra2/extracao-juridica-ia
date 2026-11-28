"""Leituras por LLM: Leitor A, Leitor B (independentes) e árbitro (só nos divergentes).

Cada resposta passa pelo validador (portão 2). Se ele recusar, a lista de erros volta para o mesmo
LLM, que corrige e devolve o JSON inteiro, até MAX_TENTATIVAS. Leitura já validada não é refeita.
"""
import json
import os

from . import estado
from .config import MAX_TENTATIVAS
from .dossie import grava as grava_dossie
from .llm import ErroLLM, extrai_json, provedor_para
from .valida import valida_obj
from .comum import ler_json, ler_texto, grava_json

ROTEIRO = {"A": "roteiro_leitor_a.md", "B": "roteiro_leitor_b.md", "arbitro": "roteiro_arbitro.md"}


def prompt_sistema(cam, papel):
    ler = lambda f: ler_texto(os.path.join(cam.prompts, f))
    return ler(ROTEIRO[papel]) + "\n\n" + ler("esquema.md")


def _grava(caminho, obj):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    grava_json(caminho, obj)


def le_um(con, cam, papel, n20, usuario, provedor=None):
    """Roda o ciclo LLM -> validador -> correção para um processo. Devolve True se validou."""
    prov = provedor or provedor_para(papel, cam)
    sistema = prompt_sistema(cam, papel)
    pedido, ultimo, erros = usuario, None, ["sem resposta"]
    for tentativa in range(1, MAX_TENTATIVAS + 1):
        try:
            obj = extrai_json(prov.completar(papel, n20, tentativa, sistema, pedido))
        except ErroLLM as e:
            erros, obj = [str(e)], None
        else:
            ultimo = obj
            erros, avisos = valida_obj(obj, cam, n20)
            if not erros:
                _grava(cam.leitura(papel, n20), obj)
                estado.registra_leitura(con, n20, papel, "validada", tentativa, "; ".join(avisos) or None,
                                        os.path.relpath(cam.leitura(papel, n20), cam.saida), prov.nome)
                estado.evento(con, f"leitura.{papel}", n20, f"validada na tentativa {tentativa}")
                return True
        estado.evento(con, f"leitura.{papel}", n20, f"tentativa {tentativa} recusada: {erros[0][:200]}")
        pedido = (usuario + "\n\n## SUA RESPOSTA ANTERIOR FOI RECUSADA PELO VALIDADOR\n" +
                  "\n".join(f"- {e}" for e in erros) +
                  "\nCorrija TODOS os erros (em geral, copie o trecho exatamente como está no documento) e devolva o JSON completo." +
                  ("\n\nResposta anterior:\n" + json.dumps(ultimo, ensure_ascii=False) if ultimo else ""))
    if ultimo:
        _grava(cam.leitura(papel, n20).replace(".json", ".rejeitada.json"), ultimo)
    estado.registra_leitura(con, n20, papel, "rejeitada", MAX_TENTATIVAS, "; ".join(erros)[:2000], None, prov.nome)
    return False


def ler(con, cam, papel, provedor=None):
    """Leitor A ou B em todos os processos que ainda não têm leitura validada desse papel."""
    cont = {"validada": 0, "rejeitada": 0, "ja_feita": 0}
    for n20 in estado.processos(con):
        if estado.status(con, n20, papel) == "validada":
            cont["ja_feita"] += 1
            continue
        dossie = grava_dossie(cam, n20)
        ok = le_um(con, cam, papel, n20, f"Leia o processo abaixo e devolva só o JSON.\n\n{dossie}", provedor)
        cont["validada" if ok else "rejeitada"] += 1
    return cont


def arbitrar(con, cam, divergentes, provedor=None):
    """Árbitro só nos processos em que A e B discordaram em algum campo crítico."""
    cont = {"validada": 0, "rejeitada": 0, "ja_feita": 0}
    for n20, campos in divergentes.items():
        if estado.status(con, n20, "arbitro") == "validada":
            cont["ja_feita"] += 1
            continue
        a = ler_json(cam.leitura("A", n20))
        b = ler_json(cam.leitura("B", n20))
        usuario = ("Dois leitores independentes discordaram nos campos: " + ", ".join(c["campo"] for c in campos) +
                   "\n\n## LEITURA A\n" + json.dumps(a, ensure_ascii=False, indent=1) +
                   "\n\n## LEITURA B\n" + json.dumps(b, ensure_ascii=False, indent=1) +
                   "\n\n## DOSSIÊ\n" + grava_dossie(cam, n20))
        ok = le_um(con, cam, "arbitro", n20, usuario, provedor)
        cont["validada" if ok else "rejeitada"] += 1
        if ok:
            final = ler_json(cam.leitura("arbitro", n20))
            final["_origem"] = "árbitro"
            _grava(cam.leitura("final", n20), final)
    return cont
