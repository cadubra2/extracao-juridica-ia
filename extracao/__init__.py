"""Pipeline de extração de valores de processos judiciais com LLM.

Leitura dupla independente (Leitor A e Leitor B), validação por código, comparação dos
campos críticos e árbitro só quando as leituras divergem. O estado fica num banco SQLite.
"""

__version__ = "1.0.0"
