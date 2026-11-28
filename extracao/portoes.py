"""Portão 1: coleta completa. Nenhum processo vai para o LLM com material faltando.

Para cada processo: capa e movimentações presentes, todo documento listado tem texto e SHA-256
registrado no banco. Um dossiê incompleto faria o LLM "chutar" o que não leu.
"""
import os

from .dossie import pasta


def portao_coleta(con, cam):
    falhas = []
    for (n20,) in con.execute("SELECT n20 FROM processo ORDER BY n20"):
        for pseudo in ("CAPA", "DATAJUD"):
            if not os.path.exists(os.path.join(pasta(cam, n20), pseudo + ".txt")):
                falhas.append(f"{n20}: sem {pseudo}")
        tot, com_sha = con.execute("SELECT COUNT(*), COUNT(sha256) FROM documento WHERE n20=?", (n20,)).fetchone()
        if not tot:
            falhas.append(f"{n20}: nenhum documento listado")
        elif com_sha < tot:
            falhas.append(f"{n20}: {tot - com_sha} documento(s) sem texto/SHA-256")
    return not falhas, falhas
