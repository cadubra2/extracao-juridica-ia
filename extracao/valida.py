"""Portão 2: valida uma leitura (Leitor A, Leitor B ou árbitro) sem IA.

Confere o esquema, os valores permitidos, se cada citação existe LITERALMENTE no documento citado,
se o valor informado está escrito na citação (ou sai de uma conta explícita) e a coerência entre campos.
Devolve (erros, avisos). Com erro, a leitura volta para o LLM com a lista de erros.
"""
import json
import re

from .comum import d20, formas_valor, fragmentos, ler_json, norm, num
from .config import DATA_BASE, LIMITE_CONFERIR
from .dossie import texto_doc

ENUM = {
    "polo_cliente": {"passivo", "ativo", "outro"},
    "em_aberto_data_base": {"sim", "nao", "incerto"},
    "resultado": {"sem sentença", "favorável ao cliente", "desfavorável", "parcialmente desfavorável", "acordo",
                  "extinto sem mérito"},
    "risco": {"Provável", "Possível", "Remota"},
    "base_valor": {"RPV/precatório", "cálculo homologado", "cálculo do credor", "condenação (sentença/acórdão)", "acordo",
                   "bloqueio judicial", "valor da causa", "estimado"},
    "confianca": {"alta", "média", "baixa"},
}
CAMPOS = ["numero", "reclamante", "reclamado", "polo_cliente", "especie", "distribuicao", "em_aberto_data_base", "motivo_fora",
          "estagio_data_base", "estagio_atual", "resultado", "risco", "justificativa_risco", "valor_causa", "valor_estimado",
          "base_valor", "valor_calculo", "numero_origem", "pagamentos_apos_data_base", "honorarios_custas_devidos",
          "honorarios_valor", "honorarios_calculo", "observacoes", "confianca", "conferir", "motivo_conferir", "citacoes"]
DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NUM = re.compile(r"\d[\d.,]*\d|\d")


def valor_no(trecho_norm, v):
    alvo = re.sub(r"\s", "", trecho_norm)
    return any(f in alvo for f in formas_valor(v))


def valida_obj(j, cam, n20_esperado=None):
    erros, avisos = [], []
    if not isinstance(j, dict):
        return ["a resposta precisa ser UM objeto JSON"], []
    falta = [c for c in CAMPOS if c not in j]
    if falta:
        erros.append("campos ausentes: " + ", ".join(falta))
    for c, ok in ENUM.items():
        if j.get(c) is not None and j.get(c) not in ok:
            erros.append(f"{c}={j.get(c)!r} fora das opções {sorted(ok)}")
    n20 = d20(j.get("numero"))
    if n20_esperado and n20 != d20(n20_esperado):
        erros.append(f"numero {j.get('numero')} não corresponde ao processo lido")
    for c in ("valor_causa", "valor_estimado", "honorarios_valor"):
        if j.get(c) is not None and not isinstance(j.get(c), (int, float)):
            erros.append(f"{c} precisa ser número ou null")
    if j.get("distribuicao") and not DATA.match(str(j["distribuicao"])):
        erros.append("distribuicao fora do formato AAAA-MM-DD")

    # citações literais: cada fragmento precisa existir no documento citado
    por_campo = {}
    for i, c in enumerate(j.get("citacoes") or []):
        if not isinstance(c, dict) or not all(k in c for k in ("campo", "doc_id", "trecho")):
            erros.append(f"citação {i} sem campo/doc_id/trecho")
            continue
        doc = texto_doc(cam, n20, c["doc_id"])
        if doc is None:
            erros.append(f"citação {i} ({c['campo']}): doc_id {c['doc_id']} não existe neste processo")
            continue
        doc_n = norm(doc)
        faltam = [f for f in fragmentos(c["trecho"]) if f not in doc_n]
        if faltam:
            erros.append(f"citação {i} ({c['campo']}): trecho não encontrado literalmente no DOC {c['doc_id']}: “{faltam[0][:90]}”")
            continue
        por_campo.setdefault(str(c["campo"]).strip(), []).append(norm(c["trecho"]))

    def exige(campo, motivo):
        if campo not in por_campo:
            erros.append(f"falta citação válida para '{campo}' ({motivo})")

    exige("polo_cliente", "obrigatória")
    exige("em_aberto_data_base", "obrigatória")
    exige("risco", "obrigatória")
    if j.get("honorarios_custas_devidos"):
        exige("honorarios_custas_devidos", "campo preenchido")
    if j.get("numero_origem"):
        exige("numero_origem", "campo preenchido")

    def confere_valor(v, campo_cit, campo_calc, nome):
        cit_v = por_campo.get(campo_cit, [])
        if j.get(campo_calc):
            antes, _, depois = str(j[campo_calc]).rpartition("=")
            res = [num(t) for t in NUM.findall(depois)]
            if not antes or not res:
                erros.append(f"{campo_calc} precisa terminar em '= <resultado>'")
            elif abs(res[-1] - v) > max(1.0, abs(v) * 0.001):
                erros.append(f"{campo_calc} termina em {res[-1]} mas {nome} é {v}")
            juntos = re.sub(r"\s", "", " ".join(cit_v))
            for t in NUM.findall(antes):
                f = num(t)
                if not any(x in juntos for x in formas_valor(f)) and not re.search(rf"(?<!\d){int(f)}(?!\d)", juntos):
                    avisos.append(f"fator {t} de {campo_calc} não aparece nas citações de {campo_cit}")
        elif cit_v and not any(valor_no(t, v) for t in cit_v):
            erros.append(f"{nome} {v} não está escrito em nenhuma citação de {campo_cit} (use {campo_calc} se for conta)")

    v = j.get("valor_estimado")
    if isinstance(v, (int, float)):
        exige("valor_estimado", "valor preenchido")
        confere_valor(v, "valor_estimado", "valor_calculo", "valor_estimado")
    h = j.get("honorarios_valor")
    if isinstance(h, (int, float)):
        if not j.get("honorarios_custas_devidos"):
            erros.append("honorarios_valor preenchido exige honorarios_custas_devidos (descrição) e sua citação")
        else:
            confere_valor(h, "honorarios_custas_devidos", "honorarios_calculo", "honorarios_valor")
    if re.search(r"honor", str(j.get("valor_calculo") or ""), re.I):
        erros.append("valor_calculo menciona honorários: valor_estimado é só o principal")
    for i, p in enumerate(j.get("pagamentos_apos_data_base") or []):
        chave = f"pagamentos_apos_data_base[{i}]"
        exige(chave, "uma citação por pagamento")
        if not isinstance(p, dict) or not DATA.match(str(p.get("data") or "")):
            erros.append(f"{chave}: data ausente ou fora do formato")
        elif p["data"] <= DATA_BASE:
            erros.append(f"{chave}: data {p['data']} não é posterior à data-base {DATA_BASE}")
        if isinstance(p, dict) and isinstance(p.get("valor"), (int, float)) and chave in por_campo \
                and not any(valor_no(t, p["valor"]) for t in por_campo[chave]):
            avisos.append(f"{chave}: valor {p['valor']} não está escrito na citação")

    # coerência entre campos
    if j.get("polo_cliente") == "outro" and (j.get("risco") != "Remota" or j.get("valor_estimado") is not None):
        erros.append("polo 'outro' (o cliente não é parte) exige risco Remota e valor_estimado null")
    if j.get("em_aberto_data_base") == "nao" and not j.get("motivo_fora"):
        erros.append("em_aberto 'nao' exige motivo_fora")
    if j.get("resultado") == "favorável ao cliente" and j.get("risco") == "Provável":
        avisos.append("resultado favorável mas risco Provável")
    if j.get("resultado") in ("desfavorável", "parcialmente desfavorável") and j.get("risco") == "Remota":
        avisos.append("resultado desfavorável mas risco Remota")
    total = (v if isinstance(v, (int, float)) else 0) + (h if isinstance(h, (int, float)) else 0)
    if total >= LIMITE_CONFERIR and not j.get("conferir"):
        erros.append(f"total (principal + honorários) ≥ R$ {LIMITE_CONFERIR:,.0f} exige conferir: true".replace(",", "."))
    return erros, avisos


def valida_arquivo(caminho, cam, n20_esperado=None):
    try:
        j = ler_json(caminho)
    except Exception as e:  # noqa: BLE001 - qualquer JSON quebrado é erro de leitura
        return [f"JSON inválido: {e}"], []
    return valida_obj(j, cam, n20_esperado)
