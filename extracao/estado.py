"""Banco de estado (SQLite): fonte única das contagens e da fila de trabalho.

Tudo é idempotente: rodar `init` de novo só atualiza o que mudou no disco, e uma leitura já validada
não é refeita (o pipeline pode ser interrompido e retomado a qualquer momento sem gastar LLM à toa).
"""
import glob
import hashlib
import json
import os
import re
import sqlite3
import time

from .comum import d20, ler_json, ler_texto

ESQUEMA = """
CREATE TABLE IF NOT EXISTS processo (
  n20 TEXT PRIMARY KEY, numero TEXT, classe TEXT, polo_ativo TEXT, polo_passivo TEXT,
  valor_causa REAL, distribuicao TEXT, n_docs INTEGER, atualizado_em TEXT);
CREATE TABLE IF NOT EXISTS documento (
  n20 TEXT, doc_id TEXT, nome TEXT, data TEXT, arquivo TEXT, bytes INTEGER, sha256 TEXT,
  atualizado_em TEXT, PRIMARY KEY (n20, doc_id));
CREATE TABLE IF NOT EXISTS leitura (
  n20 TEXT, papel TEXT, status TEXT, tentativas INTEGER DEFAULT 0, erro TEXT, arquivo TEXT,
  provedor TEXT, atualizado_em TEXT, PRIMARY KEY (n20, papel));
CREATE TABLE IF NOT EXISTS evento (ts TEXT, etapa TEXT, n20 TEXT, msg TEXT);
"""


def agora():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def conecta(cam):
    os.makedirs(cam.saida, exist_ok=True)
    con = sqlite3.connect(cam.banco, timeout=60)
    con.executescript(ESQUEMA)
    return con


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def le_capa(texto):
    """Extrai classe, partes, valor da causa e distribuição do texto da capa."""
    def campo(rotulo):
        m = re.search(rf"^{rotulo}:\s*(.+)$", texto, re.M)
        return m.group(1).strip() if m else None
    classe = re.search(r"^Processo [\d.\-]+ - (.+)$", texto, re.M)
    valor = re.search(r"Valor da causa:\s*R\$\s*([\d.]+,\d{2})", texto)
    dist = re.search(r"Data da distribuição:\s*(\d{2})/(\d{2})/(\d{4})", texto)
    return {
        "classe": classe.group(1).strip() if classe else None,
        "polo_ativo": campo("Polo ativo"),
        "polo_passivo": campo("Polo passivo"),
        "valor_causa": float(valor.group(1).replace(".", "").replace(",", ".")) if valor else None,
        "distribuicao": f"{dist.group(3)}-{dist.group(2)}-{dist.group(1)}" if dist else None,
    }


def init(cam):
    """Cria/atualiza o banco a partir de dados/processos/<n20>/ (capa, movimentações e documentos)."""
    con = conecta(cam)
    ts = agora()
    for pasta in sorted(glob.glob(os.path.join(cam.dados, "*", "processo.json"))):
        base = os.path.dirname(pasta)
        meta = ler_json(pasta)
        n20 = d20(meta["numero"])
        capa_txt = ler_texto(os.path.join(base, "CAPA.txt")) if os.path.exists(os.path.join(base, "CAPA.txt")) else ""
        c = le_capa(capa_txt)
        con.execute("INSERT INTO processo (n20, numero, classe, polo_ativo, polo_passivo, valor_causa, distribuicao, n_docs, atualizado_em) "
                    "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(n20) DO UPDATE SET classe=excluded.classe, polo_ativo=excluded.polo_ativo, "
                    "polo_passivo=excluded.polo_passivo, valor_causa=excluded.valor_causa, distribuicao=excluded.distribuicao, "
                    "n_docs=excluded.n_docs, atualizado_em=excluded.atualizado_em",
                    (n20, meta["numero"], c["classe"], c["polo_ativo"], c["polo_passivo"], c["valor_causa"], c["distribuicao"],
                     len(meta.get("documentos", [])), ts))
        for d in meta.get("documentos", []):
            arq = os.path.join(base, "docs", f"{d['id']}.txt")
            existe = os.path.exists(arq)
            con.execute("INSERT INTO documento (n20, doc_id, nome, data, arquivo, bytes, sha256, atualizado_em) VALUES (?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(n20, doc_id) DO UPDATE SET nome=excluded.nome, data=excluded.data, arquivo=excluded.arquivo, "
                        "bytes=excluded.bytes, sha256=excluded.sha256, atualizado_em=excluded.atualizado_em",
                        (n20, str(d["id"]), d["nome"], d.get("data"), os.path.relpath(arq, cam.dados) if existe else None,
                         os.path.getsize(arq) if existe else None, sha256(arq) if existe else None, ts))
    evento(con, "estado.init", None, "banco atualizado a partir do disco")
    con.commit()
    return con


def evento(con, etapa, n20, msg):
    con.execute("INSERT INTO evento VALUES (?,?,?,?)", (agora(), etapa, n20, msg))


def processos(con):
    return [n for (n,) in con.execute("SELECT n20 FROM processo ORDER BY n20")]


def status(con, n20, papel):
    r = con.execute("SELECT status FROM leitura WHERE n20=? AND papel=?", (n20, papel)).fetchone()
    return r[0] if r else None


def registra_leitura(con, n20, papel, st, tentativas, erro, arquivo, provedor):
    con.execute("INSERT INTO leitura (n20, papel, status, tentativas, erro, arquivo, provedor, atualizado_em) VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(n20, papel) DO UPDATE SET status=excluded.status, tentativas=excluded.tentativas, erro=excluded.erro, "
                "arquivo=excluded.arquivo, provedor=excluded.provedor, atualizado_em=excluded.atualizado_em",
                (n20, papel, st, tentativas, erro, arquivo, provedor, agora()))
    con.commit()


def resumo(con):
    linhas = ["PROCESSOS: %d" % con.execute("SELECT COUNT(*) FROM processo").fetchone()[0],
              "DOCUMENTOS: %d (com SHA-256: %d)" % con.execute("SELECT COUNT(*), COUNT(sha256) FROM documento").fetchone()]
    for papel, st, n in con.execute("SELECT papel, status, COUNT(*) FROM leitura GROUP BY 1, 2 ORDER BY 1, 2"):
        linhas.append(f"  leitura {papel:<10} {st:<12} {n}")
    return "\n".join(linhas)
