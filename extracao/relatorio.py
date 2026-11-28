"""Relatório final: uma linha por processo (CSV) e os totais por risco, para a resposta à auditoria."""
import csv
import os
from collections import defaultdict

from .audita import final, numero
from .comum import fmt, ler_json

COLUNAS = ["numero", "reclamante", "polo_cliente", "especie", "em_aberto_data_base", "estagio_data_base", "estagio_atual",
           "risco", "valor_estimado", "honorarios_valor", "total", "base_valor", "pagamentos_apos_data_base",
           "fonte_final", "conferir", "alertas"]


def gera(con, cam, auditoria):
    linhas, totais = [], defaultdict(float)
    for n20, a in sorted(auditoria.items()):
        j = final(cam, n20) or {}
        total = numero(j.get("valor_estimado")) + numero(j.get("honorarios_valor"))
        entra = j and j.get("polo_cliente") != "outro" and j.get("em_aberto_data_base") != "nao" and not a["nao_soma"]
        if entra:
            totais[j.get("risco")] += total
        pags = "; ".join(f"{p.get('data')} R$ {p.get('valor')} ({p.get('forma')})" for p in j.get("pagamentos_apos_data_base") or [])
        linhas.append({"numero": fmt(n20), "reclamante": j.get("reclamante"), "polo_cliente": j.get("polo_cliente"),
                       "especie": j.get("especie"), "em_aberto_data_base": j.get("em_aberto_data_base"),
                       "estagio_data_base": j.get("estagio_data_base"), "estagio_atual": j.get("estagio_atual"),
                       "risco": j.get("risco"), "valor_estimado": j.get("valor_estimado"), "honorarios_valor": j.get("honorarios_valor"),
                       "total": total if entra else 0, "base_valor": j.get("base_valor"), "pagamentos_apos_data_base": pags,
                       "fonte_final": a["fonte_final"], "conferir": "sim" if a["conferir"] else "não",
                       "alertas": " | ".join(a["alertas"])})
    fp = os.path.join(cam.saida, "relatorio.csv")
    with open(fp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS, delimiter=";")
        w.writeheader()
        w.writerows(linhas)
    return fp, dict(totais), linhas


def totais_de(cam, n20s, papel):
    """Totais por risco usando só as leituras de um papel (ex.: 'A'), para medir o erro que a dupla leitura evitou."""
    import json
    tot = defaultdict(float)
    for n20 in n20s:
        fp = cam.leitura(papel, n20)
        if not os.path.exists(fp):
            continue
        j = ler_json(fp)
        if j.get("polo_cliente") != "outro" and j.get("em_aberto_data_base") != "nao":
            tot[j.get("risco")] += numero(j.get("valor_estimado")) + numero(j.get("honorarios_valor"))
    return dict(tot)
