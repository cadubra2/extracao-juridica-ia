"""Portão 3: compara Leitor A × Leitor B por código, campo crítico a campo crítico.

Quando concordam em tudo, a leitura final é a do B com as citações dos dois. Quando discordam em
qualquer campo crítico, o processo vai para o árbitro com a lista exata dos campos divergentes.
"""
import json
import os

from . import estado
from .comum import d20, fmt, grava_json, ler_json, norm

CRITICOS = ["polo_cliente", "em_aberto_data_base", "resultado", "risco", "valor_estimado", "base_valor",
            "numero_origem", "pagamentos_apos_data_base", "honorarios_custas_devidos", "honorarios_valor"]


def mesmo_valor(a, b):
    """Tolerância de R$ 10 ou 1%: arredondamento e correção monetária não são divergência."""
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(10.0, 0.01 * max(abs(a), abs(b)))


def difere(campo, a, b):
    va, vb = a.get(campo), b.get(campo)
    if campo in ("valor_estimado", "honorarios_valor"):
        return not mesmo_valor(va, vb)
    if campo == "numero_origem":
        return d20(va) != d20(vb)
    if campo == "pagamentos_apos_data_base":
        pa = sorted((p.get("data"), p.get("valor") or 0) for p in va or [])
        pb = sorted((p.get("data"), p.get("valor") or 0) for p in vb or [])
        return len(pa) != len(pb) or any(x[0] != y[0] or not mesmo_valor(x[1], y[1]) for x, y in zip(pa, pb))
    if campo == "honorarios_custas_devidos":  # texto livre: só importa se um viu honorários e o outro não
        return bool(va) != bool(vb)
    return norm(va) != norm(vb)


def divergencias(a, b):
    d = [{"campo": c, "A": a.get(c), "B": b.get(c)} for c in CRITICOS if difere(c, a, b)]
    # Encerrado antes da data-base segundo os DOIS leitores: o processo não entra nos totais, então
    # divergência só de valor, base, resultado ou honorários é irrelevante (não gasta árbitro).
    if a.get("em_aberto_data_base") == "nao" and b.get("em_aberto_data_base") == "nao":
        d = [x for x in d if x["campo"] not in ("valor_estimado", "base_valor", "resultado", "honorarios_custas_devidos", "honorarios_valor")]
    return d


def compara(con, cam):
    divs, resumo = {}, {"concordam": 0, "divergentes": 0, "faltando_leitura": 0}
    for n20 in estado.processos(con):
        if estado.status(con, n20, "A") != "validada" or estado.status(con, n20, "B") != "validada":
            resumo["faltando_leitura"] += 1
            continue
        a = ler_json(cam.leitura("A", n20))
        b = ler_json(cam.leitura("B", n20))
        d = divergencias(a, b)
        if d:
            divs[n20] = d
            resumo["divergentes"] += 1
            st = "divergente"
        else:
            resumo["concordam"] += 1
            st = "concordam"
            final = dict(b)
            final["citacoes"] = (b.get("citacoes") or []) + [dict(c, leitor="A") for c in a.get("citacoes") or []]
            final["_origem"] = "A e B concordam"
            os.makedirs(os.path.dirname(cam.leitura("final", n20)), exist_ok=True)
            grava_json(cam.leitura("final", n20), final)
        estado.registra_leitura(con, n20, "comparacao", st, 1, json.dumps([x["campo"] for x in d], ensure_ascii=False), None, "código")
    grava_json(os.path.join(cam.saida, "divergencias.json"), {fmt(k): v for k, v in divs.items()})
    return resumo, divs
