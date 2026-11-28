"""Linha de comando do pipeline.

  python -m extracao tudo                 roda tudo de ponta a ponta (padrão: modo simulado)
  python -m extracao init                 cria/atualiza o banco a partir de dados/processos
  python -m extracao coleta               portão 1: confere se a coleta está completa
  python -m extracao ler A|B              leitura independente (com validação e nova tentativa)
  python -m extracao comparar             portão 3: A × B por campo crítico
  python -m extracao arbitrar             árbitro nos divergentes
  python -m extracao auditar              portão 4: regras de coerência na leitura final
  python -m extracao relatorio            gera saida/relatorio.csv e os totais
  python -m extracao valida ARQ N20       portão 2 avulso: valida um JSON de leitura
  python -m extracao resumo               contagens do banco
"""
import json
import sys

from . import estado
from .audita import audita
from .compara import compara
from .config import Caminhos, carrega_env
from .leitura import arbitrar, ler
from .portoes import portao_coleta
from .relatorio import gera, totais_de
from .valida import valida_arquivo
from .comum import ler_json


def brl(v):
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def rodar_tudo(cam, saida=print):
    con = estado.init(cam)
    saida(f"[1/7] banco: {len(estado.processos(con))} processos")
    ok, falhas = portao_coleta(con, cam)
    saida(f"[2/7] portão 1 (coleta): {'OK' if ok else 'FALHA'}")
    if not ok:
        for f in falhas:
            saida("      " + f)
        return None
    saida(f"[3/7] Leitor A: {ler(con, cam, 'A')}")
    saida(f"[4/7] Leitor B: {ler(con, cam, 'B')}")
    resumo, divs = compara(con, cam)
    saida(f"[5/7] portão 3 (A × B): {resumo}")
    for n20, d in divs.items():
        saida(f"      {n20}: divergem em " + ", ".join(x["campo"] for x in d))
    saida(f"[6/7] árbitro: {arbitrar(con, cam, divs)}")
    aud = audita(con, cam)
    fp, totais, linhas = gera(con, cam, aud)
    saida(f"[7/7] auditoria e relatório: {fp}")
    so_a = totais_de(cam, list(aud), "A")
    saida("      risco      final (A+B+árbitro)   só com o Leitor A")
    for r in ("Provável", "Possível", "Remota"):
        saida(f"      {r:<9}  {brl(totais.get(r, 0)):>19}   {brl(so_a.get(r, 0)):>17}")
    erro = sum(abs(totais.get(r, 0) - so_a.get(r, 0)) for r in ("Provável", "Possível", "Remota"))
    saida(f"      diferença evitada pela leitura dupla: {brl(erro)}")
    saida(f"      para revisão humana: {sum(1 for a in aud.values() if a['conferir'])} de {len(aud)}")
    return {"divergentes": list(divs), "totais": totais, "so_leitor_a": so_a, "auditoria": aud, "linhas": linhas}


def main(argv):
    carrega_env()
    cam = Caminhos()
    cmd = argv[0] if argv else "tudo"
    if cmd == "tudo":
        return 0 if rodar_tudo(cam) is not None else 1
    if cmd == "valida" and len(argv) >= 2:
        erros, avisos = valida_arquivo(argv[1], cam, argv[2] if len(argv) > 2 else None)
        print("ERRO" if erros else "OK")
        for e in erros:
            print("  ERRO:", e)
        for a in avisos:
            print("  AVISO:", a)
        return 1 if erros else 0
    con = estado.init(cam) if cmd == "init" else estado.conecta(cam)
    if cmd == "init" or cmd == "resumo":
        print(estado.resumo(con))
    elif cmd == "coleta":
        ok, falhas = portao_coleta(con, cam)
        print("PORTÃO 1:", "OK" if ok else "FALHA", *falhas, sep="\n  ")
        return 0 if ok else 1
    elif cmd == "ler" and len(argv) > 1 and argv[1] in ("A", "B"):
        print(ler(con, cam, argv[1]))
    elif cmd == "comparar":
        print(compara(con, cam)[0])
    elif cmd == "arbitrar":
        divs = ler_json(cam.saida + "/divergencias.json")
        print(arbitrar(con, cam, {estado.d20(k): v for k, v in divs.items()}))
    elif cmd == "auditar":
        aud = audita(con, cam)
        for a in aud.values():
            print(a["numero"], "|", a["fonte_final"], "|", "; ".join(a["alertas"]) or "sem alertas")
    elif cmd == "relatorio":
        fp, totais, _ = gera(con, cam, audita(con, cam))
        print(fp, {k: brl(v) for k, v in totais.items()})
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
