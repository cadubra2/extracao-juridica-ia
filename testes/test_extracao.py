"""Testes do pipeline (rodam sem chave de API, no modo simulado).

    python -m unittest discover -s testes -v
"""
import copy
import json
import os
import shutil
import tempfile
import unittest

from extracao.comum import formas_valor, fragmentos, ler_json, norm, num
from extracao.compara import divergencias
from extracao.config import RAIZ, Caminhos
from extracao.llm import extrai_json
from extracao.valida import valida_obj

P1 = "08001011220238990001"
P2 = "08002022320228990002"
P3 = "08003033420258990001"
P4 = "08004044520248990003"


def gravada(papel, n20, tentativa=1):
    fp = os.path.join(RAIZ, "respostas_gravadas", papel, f"{n20}_{tentativa}.json")
    return ler_json(fp)


class TemporarioMixin:
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cam = Caminhos(dados=os.path.join(RAIZ, "dados", "processos"), saida=self.tmp,
                            respostas=os.path.join(RAIZ, "respostas_gravadas"))
        os.environ["LLM_PROVEDOR"] = "simulado"
        for k in ("LLM_PROVEDOR_A", "LLM_PROVEDOR_B", "LLM_PROVEDOR_ARBITRO"):
            os.environ.pop(k, None)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestComum(unittest.TestCase):
    def test_norm_ignora_acento_aspas_e_quebra(self):
        self.assertEqual(norm("“Águas”  de\nExemplo"), "aguas de exemplo")
        self.assertEqual(norm("hono-\nrários"), "honorarios")

    def test_fragmentos_com_reticencias(self):
        self.assertEqual(fragmentos("condenar a ré ao pagamento ... a título de danos morais"),
                         ["condenar a re ao pagamento", "a titulo de danos morais"])

    def test_formas_valor(self):
        self.assertTrue({"3.000,00", "3000,00", "3.000", "3000"} <= formas_valor(3000.0))
        self.assertIn("1.234,56", formas_valor(1234.56))

    def test_num(self):
        self.assertEqual(num("3.000,00"), 3000.0)
        self.assertEqual(num("1.234.567"), 1234567.0)
        self.assertEqual(num("12000"), 12000.0)

    def test_extrai_json_com_cerca(self):
        self.assertEqual(extrai_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(extrai_json('Segue: {"a": {"b": 2}} fim'), {"a": {"b": 2}})


class TestValidador(TemporarioMixin, unittest.TestCase):
    def test_leitura_correta_passa(self):
        erros, _ = valida_obj(gravada("B", P1), self.cam, P1)
        self.assertEqual(erros, [])

    def test_citacao_parafraseada_e_recusada(self):
        erros, _ = valida_obj(gravada("A", P3, 1), self.cam, P3)
        self.assertTrue(any("não encontrado literalmente" in e for e in erros), erros)

    def test_valor_que_nao_esta_na_citacao_e_recusado(self):
        j = gravada("B", P1)
        j["valor_calculo"] = None  # sem a conta, 12000 precisa estar escrito na citação, e não está
        erros, _ = valida_obj(j, self.cam, P1)
        self.assertTrue(any("não está escrito" in e for e in erros), erros)

    def test_conta_que_nao_fecha_e_recusada(self):
        j = gravada("B", P1)
        j["valor_calculo"] = "3000 x 4 = 13000"
        erros, _ = valida_obj(j, self.cam, P1)
        self.assertTrue(any("termina em" in e for e in erros), erros)

    def test_polo_outro_exige_remota_e_valor_nulo(self):
        j = gravada("B", P4)
        j["risco"] = "Possível"
        erros, _ = valida_obj(j, self.cam, P4)
        self.assertTrue(any("polo 'outro'" in e for e in erros), erros)

    def test_total_alto_exige_conferencia(self):
        j = gravada("B", P3)
        j["conferir"] = False
        erros, _ = valida_obj(j, self.cam, P3)
        self.assertTrue(any("exige conferir" in e for e in erros), erros)

    def test_pagamento_antes_da_data_base_e_recusado(self):
        j = gravada("B", P2)
        j["pagamentos_apos_data_base"][0]["data"] = "2025-11-30"
        erros, _ = valida_obj(j, self.cam, P2)
        self.assertTrue(any("não é posterior" in e for e in erros), erros)

    def test_campo_ausente(self):
        j = gravada("B", P1)
        del j["risco"]
        erros, _ = valida_obj(j, self.cam, P1)
        self.assertTrue(any("campos ausentes" in e for e in erros), erros)


class TestComparacao(unittest.TestCase):
    def test_honorarios_somados_ao_principal_divergem(self):
        d = divergencias(gravada("A", P2), gravada("B", P2))
        self.assertEqual([x["campo"] for x in d], ["valor_estimado"])

    def test_cliente_que_nao_e_parte_diverge_em_tudo_que_importa(self):
        campos = {x["campo"] for x in divergencias(gravada("A", P4), gravada("B", P4))}
        self.assertEqual(campos, {"polo_cliente", "risco", "valor_estimado", "base_valor"})

    def test_diferenca_pequena_de_valor_nao_e_divergencia(self):
        a, b = gravada("B", P1), copy.deepcopy(gravada("B", P1))
        b["valor_estimado"] = 12005.0  # dentro da tolerância de R$ 10
        self.assertEqual(divergencias(a, b), [])

    def test_encerrados_pelos_dois_ignoram_valor(self):
        a, b = gravada("B", P1), copy.deepcopy(gravada("B", P1))
        for x in (a, b):
            x["em_aberto_data_base"] = "nao"
        b["valor_estimado"] = 99999.0
        self.assertEqual(divergencias(a, b), [])


class TestPipelineSimulado(TemporarioMixin, unittest.TestCase):
    def rodar(self):
        from extracao.__main__ import rodar_tudo
        return rodar_tudo(self.cam, saida=lambda *_: None)

    def test_ponta_a_ponta(self):
        r = self.rodar()
        self.assertEqual(sorted(r["divergentes"]), [P2, P4])
        self.assertAlmostEqual(r["totais"]["Provável"], 24200.0)   # 12.000 + 1.200 (P1) + 10.000 + 1.000 (P2)
        self.assertAlmostEqual(r["totais"]["Possível"], 25000.0)   # P3; o P4 saiu porque o cliente não é parte
        self.assertAlmostEqual(r["totais"]["Remota"], 15000.0)
        self.assertAlmostEqual(r["so_leitor_a"]["Possível"], 33000.0)  # o Leitor A sozinho erraria em R$ 9.000
        finais = {n: r["auditoria"][n]["fonte_final"] for n in r["auditoria"]}
        self.assertEqual(finais[P2], "árbitro")
        self.assertEqual(finais[P1], "A e B concordam")
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "relatorio.csv")))

    def test_nova_tentativa_depois_da_recusa(self):
        self.rodar()
        import sqlite3
        con = sqlite3.connect(self.cam.banco)
        st, tent = con.execute("SELECT status, tentativas FROM leitura WHERE n20=? AND papel='A'", (P3,)).fetchone()
        self.assertEqual((st, tent), ("validada", 2))

    def test_reexecucao_nao_refaz_leituras(self):
        self.rodar()
        from extracao import estado
        from extracao.leitura import ler
        con = estado.conecta(self.cam)
        self.assertEqual(ler(con, self.cam, "A"), {"validada": 0, "rejeitada": 0, "ja_feita": 5})


if __name__ == "__main__":
    unittest.main()
