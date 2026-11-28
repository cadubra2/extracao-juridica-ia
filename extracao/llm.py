"""Provedores de LLM: simulado (respostas gravadas, sem chave), OpenAI e Anthropic.

Cada papel (Leitor A, Leitor B, árbitro) pode usar um provedor diferente, o que deixa as leituras
ainda mais independentes: LLM_PROVEDOR_A=openai e LLM_PROVEDOR_B=anthropic, por exemplo.
Os SDKs só são importados no modo real, então o modo simulado roda só com a biblioteca padrão.
"""
import glob
import json
import os
import re
from .comum import ler_texto


class ErroLLM(RuntimeError):
    pass


def extrai_json(texto):
    """Pega o primeiro objeto JSON da resposta (tolera cercas ```json e texto antes/depois)."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (texto or "").strip())
    i = t.find("{")
    if i < 0:
        raise ErroLLM("a resposta não contém um objeto JSON")
    try:
        return json.JSONDecoder().raw_decode(t[i:])[0]
    except ValueError as e:
        raise ErroLLM(f"JSON inválido na resposta: {e}") from e


class Simulado:
    """Devolve respostas gravadas em respostas_gravadas/<papel>/<n20>_<tentativa>.json.
    Serve para demonstrar o pipeline de ponta a ponta sem chave de API, inclusive a recusa do
    validador seguida de nova tentativa (basta gravar _1 com erro e _2 corrigida)."""
    nome = "simulado"

    def __init__(self, pasta):
        self.pasta = pasta

    def completar(self, papel, n20, tentativa, sistema, usuario):
        base = os.path.join(self.pasta, papel)
        alvo = os.path.join(base, f"{n20}_{tentativa}.json")
        if not os.path.exists(alvo):
            existentes = sorted(glob.glob(os.path.join(base, f"{n20}_*.json")))
            if not existentes:
                raise ErroLLM(f"sem resposta gravada para {papel}/{n20}")
            alvo = existentes[-1]
        return ler_texto(alvo)


class OpenAIProvedor:
    nome = "openai"

    def __init__(self):
        from openai import OpenAI  # importado só no modo real
        self.cliente = OpenAI()  # lê OPENAI_API_KEY do ambiente
        self.modelo = os.environ.get("OPENAI_MODELO", "gpt-4.1-mini")

    def completar(self, papel, n20, tentativa, sistema, usuario):
        r = self.cliente.chat.completions.create(
            model=self.modelo,
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
        )
        return r.choices[0].message.content


# Modelos que aceitam o fallback do lado do servidor quando o pedido é recusado.
_COM_FALLBACK = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2")


class AnthropicProvedor:
    nome = "anthropic"

    def __init__(self):
        import anthropic  # importado só no modo real
        self.cliente = anthropic.Anthropic()  # lê ANTHROPIC_API_KEY do ambiente
        self.modelo = os.environ.get("ANTHROPIC_MODELO", "claude-opus-5-5")
        self.esforco = os.environ.get("ANTHROPIC_ESFORCO", "high")

    def completar(self, papel, n20, tentativa, sistema, usuario):
        extra = {}
        if self.modelo in _COM_FALLBACK:
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        r = self.cliente.beta.messages.create(
            model=self.modelo,
            max_tokens=16000,
            system=sistema,
            messages=[{"role": "user", "content": usuario}],
            output_config={"effort": self.esforco},
            **extra,
        )
        if r.stop_reason == "refusal":
            raise ErroLLM("o modelo recusou o pedido")
        return "".join(b.text for b in r.content if b.type == "text")


def provedor_para(papel, cam):
    """LLM_PROVEDOR_<PAPEL> tem prioridade sobre LLM_PROVEDOR; o padrão é o simulado."""
    nome = (os.environ.get(f"LLM_PROVEDOR_{papel.upper()}") or os.environ.get("LLM_PROVEDOR") or "simulado").lower()
    if nome == "simulado":
        return Simulado(cam.respostas)
    if nome == "openai":
        return OpenAIProvedor()
    if nome == "anthropic":
        return AnthropicProvedor()
    raise ErroLLM(f"provedor desconhecido: {nome} (use simulado, openai ou anthropic)")
