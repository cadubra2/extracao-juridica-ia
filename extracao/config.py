"""Configuração: caminhos do projeto, data-base da posição e leitura do arquivo .env (sem dependências)."""
import os
from dataclasses import dataclass, field

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Data-base da posição pedida pela auditoria: "processos em aberto em 31/12/2025".
DATA_BASE = "2025-12-31"

# Cliente fictício defendido pelo escritório, e entidades parecidas que NÃO são o cliente.
CLIENTE = "Companhia de Águas Exemplo S/A"
CLIENTE_CNPJ = "11.222.333/0001-81"

# Leitura que sai acima deste total (principal + honorários) exige conferência humana.
LIMITE_CONFERIR = 20_000.0
# Quantas vezes o LLM pode tentar de novo depois que o validador recusa a leitura.
MAX_TENTATIVAS = 3


@dataclass
class Caminhos:
    """Onde ficam os dados de entrada, as saídas e as respostas gravadas (modo simulado)."""
    dados: str = field(default_factory=lambda: os.environ.get("EXTRACAO_DADOS", os.path.join(RAIZ, "dados", "processos")))
    saida: str = field(default_factory=lambda: os.environ.get("EXTRACAO_SAIDA", os.path.join(RAIZ, "saida")))
    respostas: str = field(default_factory=lambda: os.environ.get("EXTRACAO_RESPOSTAS", os.path.join(RAIZ, "respostas_gravadas")))
    prompts: str = os.path.join(RAIZ, "prompts")

    @property
    def banco(self):
        return os.path.join(self.saida, "estado.sqlite")

    def leitura(self, papel, n20):
        return os.path.join(self.saida, "leituras", papel, n20 + ".json")

    def dossie(self, n20):
        return os.path.join(self.saida, "dossies", n20 + ".md")


def carrega_env(caminho=None):
    """Lê um arquivo .env simples (CHAVE=valor) sem sobrescrever o que já está no ambiente."""
    caminho = caminho or os.path.join(RAIZ, ".env")
    if not os.path.exists(caminho):
        return
    with open(caminho, encoding="utf-8") as f:
        linhas = f.read().splitlines()
    for linha in linhas:
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))
