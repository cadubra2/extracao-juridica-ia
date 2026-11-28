"""Portão 4: auditoria por código sobre a leitura FINAL de cada processo (sem IA).

Regras de coerência cruzam a leitura com as movimentações e com os outros processos. Cada alerta
vira um item na lista de revisão humana; nada é corrigido automaticamente.
"""
import json
import os
import re

from . import estado
from .comum import d20, fmt, grava_json, ler_json
from .config import DATA_BASE
from .dossie import documentos, texto_doc

LIMITE_EXCEPCIONAL = 300_000
TRANSITO = re.compile(r"tr[aâ]nsito em julgado", re.I)
EXECUCAO = re.compile(r"cumprimento de senten[cç]a|execu[cç][aã]o|rpv|precat[oó]rio|homologado o c[aá]lculo", re.I)
PAGAMENTO = re.compile(r"dep[oó]sito|alvar[aá]|pagamento|rpv|acordo|comprovante", re.I)


def movimentos(cam, n20):
    """[(AAAA-MM-DD, texto)] a partir do DATAJUD.txt."""
    out = []
    for linha in (texto_doc(cam, n20, "DATAJUD") or "").splitlines():
        m = re.match(r"\s*(\d{2})/(\d{2})/(\d{4})\s*-\s*(.+)", linha)
        if m:
            out.append((f"{m.group(3)}-{m.group(2)}-{m.group(1)}", m.group(4)))
    return out


def final(cam, n20):
    fp = cam.leitura("final", n20)
    return ler_json(fp) if os.path.exists(fp) else None


def numero(x):
    return x if isinstance(x, (int, float)) else 0


def regras(j, cam, n20, escopo, valor_causa):
    al = []
    mov = movimentos(cam, n20)
    transito = any(TRANSITO.search(t) for d, t in mov if d <= DATA_BASE)
    execucao = any(EXECUCAO.search(t) for d, t in mov)
    risco, aberto, base = j.get("risco"), j.get("em_aberto_data_base"), j.get("base_valor")
    res = j.get("resultado") or ""
    v = j.get("valor_estimado")
    total = numero(v) + numero(j.get("honorarios_valor"))
    if risco == "Provável" and base == "valor da causa" and not transito and not execucao:
        al.append("R1 Provável pelo valor da causa sem trânsito nem execução nas movimentações")
    if risco == "Possível" and transito and res in ("desfavorável", "parcialmente desfavorável"):
        al.append("R2 movimentações registram trânsito em julgado, mas o risco está Possível")
    if (j.get("distribuicao") or "") > DATA_BASE and aberto == "sim":
        al.append(f"R3 distribuído em {j.get('distribuicao')} e marcado em aberto na data-base")
    if risco == "Provável" and not total:
        al.append("R5 Provável sem valor (nem principal nem honorários)")
    if risco == "Provável" and res == "favorável ao cliente":
        al.append("R6 resultado favorável ao cliente, mas risco Provável")
    if risco == "Remota" and res in ("desfavorável", "parcialmente desfavorável"):
        al.append("R7 resultado desfavorável, mas risco Remota")
    if isinstance(v, (int, float)) and valor_causa and v > 50 * valor_causa and v > 20000:
        al.append(f"R8 valor estimado é mais de 50× o valor da causa (R$ {valor_causa:,.2f})")
    if aberto == "nao" and j.get("pagamentos_apos_data_base"):
        al.append("R9 marcado como encerrado antes da data-base, mas com pagamento depois")
    nao_soma = False
    origem = d20(j.get("numero_origem"))
    if origem and origem != n20:
        if origem in escopo:
            nao_soma = True
            al.append(f"R12 mesma dívida do processo {fmt(origem)}: o valor NÃO soma no total")
        else:
            al.append(f"R12 processo de origem {fmt(origem)} fora da lista: conferir quem informa a dívida")
    nomes = {str(d["id"]): d["nome"] for d in documentos(cam, n20)}
    for i, p in enumerate(j.get("pagamentos_apos_data_base") or []):
        docs = [nomes.get(str(c.get("doc_id")), "") for c in j.get("citacoes") or [] if c.get("campo") == f"pagamentos_apos_data_base[{i}]"]
        mov_pag = any(d > DATA_BASE and PAGAMENTO.search(t) for d, t in mov)
        if not any(PAGAMENTO.search(n) for n in docs) and not mov_pag:
            al.append(f"R16 pagamento de {p.get('data')} sem comprovante citado nem movimento correspondente")
    excepcional = total >= LIMITE_EXCEPCIONAL
    if excepcional:
        al.append("R17 caso excepcional (≥ R$ 300 mil): o valor a informar depende do revisor")
    return al, nao_soma, excepcional


def audita(con, cam):
    escopo = set(estado.processos(con))
    res = {}
    for n20 in sorted(escopo):
        j = final(cam, n20)
        if not j:
            res[n20] = {"numero": fmt(n20), "fonte_final": None, "alertas": ["R0 sem leitura final"], "nao_soma": False,
                        "excepcional": False, "conferir": True}
            continue
        vc = con.execute("SELECT valor_causa FROM processo WHERE n20=?", (n20,)).fetchone()[0]
        al, nao_soma, exc = regras(j, cam, n20, escopo, vc)
        res[n20] = {"numero": fmt(n20), "fonte_final": j.get("_origem"), "alertas": al, "nao_soma": nao_soma,
                    "excepcional": exc, "conferir": bool(j.get("conferir")) or bool(al)}
    grava_json(os.path.join(cam.saida, "auditoria.json"), res)
    return res
