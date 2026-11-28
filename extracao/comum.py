"""Funções comuns: números CNJ, normalização de texto para conferir citações e valores em reais."""
import re
import unicodedata


def d20(s):
    """Só os 20 dígitos do número CNJ."""
    return re.sub(r"\D", "", str(s or ""))


def fmt(n):
    """'08001011220238990001' -> '0800101-12.2023.8.99.0001'."""
    n = d20(n)
    return f"{n[:7]}-{n[7:9]}.{n[9:13]}.{n[13]}.{n[14:16]}.{n[16:]}" if len(n) == 20 else n


def norm(t):
    """Texto normalizado para comparar citação × documento: sem acento, minúsculo, aspas e traços
    unificados, hifenização de quebra de linha desfeita e espaços colapsados. Assim, a citação só
    falha quando o LLM de fato mudou palavras, e não por causa de acento ou quebra de linha."""
    t = str(t or "")
    t = re.sub(r"-\s*\n\s*", "", t)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[\"'`´“”‘’«»]", "", t)
    t = re.sub(r"[‐-―−–—]", "-", t)
    return re.sub(r"\s+", " ", t).strip()


def fragmentos(trecho):
    """Uma citação pode pular um pedaço com '...' ou '…': cada fragmento (>= 12 caracteres) precisa existir."""
    partes = re.split(r"\s*(?:\.\.\.|…|\[\.\.\.\]|\(\.\.\.\))\s*", str(trecho or ""))
    return [p for p in (norm(x) for x in partes) if len(p) >= 12] or [norm(trecho)]


REAIS = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:,\d{1,2})?)")


def valor_br(s):
    """'11.000,00' -> 11000.0"""
    s = str(s).strip()
    s = s.replace(".", "").replace(",", ".") if "," in s else s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def valores_no_texto(t):
    return [v for v in (valor_br(m.group(1)) for m in REAIS.finditer(str(t or ""))) if v is not None]


def formas_valor(v):
    """Grafias possíveis de um valor para achá-lo no texto (3000.0 -> '3.000,00', '3000,00', '3.000', '3000')."""
    inteiro = int(round(v * 100)) // 100
    cent = int(round(v * 100)) % 100
    mil = f"{inteiro:,}".replace(",", ".")
    out = {f"{mil},{cent:02d}", f"{inteiro},{cent:02d}"}
    if cent == 0:
        out |= {mil, str(inteiro)}
    return out


def num(t):
    """Número escrito numa conta: '3.000,00' -> 3000.0; '3000.0' -> 3000.0; '1.234.567' -> 1234567.0."""
    if "," in t:
        return float(t.replace(".", "").replace(",", "."))
    if t.count(".") > 1 or (t.count(".") == 1 and len(t.split(".")[1]) == 3):
        return float(t.replace(".", ""))
    return float(t)


def ler_texto(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


def ler_json(caminho):
    import json
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def grava_json(caminho, obj):
    import json
    import os
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def escreve_texto(caminho, texto):
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(texto)
