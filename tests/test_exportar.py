# -*- coding: utf-8 -*-
# O historico em CSV: so com a Kraken, com os numeros no formato do idioma e o credito.
import csv
import os
import sys
import tempfile
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador as sim  # noqa: E402
from test_market import BTC  # noqa: E402
from test_periodos import Base  # noqa: E402

from marketToolsLib import exportar as exp, servico as srv  # noqa: E402


class Exportar(Base):
	def historico(self, s, periodo, item=BTC):
		saida = []
		s.historico(item, periodo, lambda *r: saida.append(r))
		h, erro, _fonte = saida[0]
		self.assertIsNone(erro)
		return h

	def ler(self, h, moeda, separador=";"):
		return list(csv.reader(exp.texto("Bitcoin", h, moeda).splitlines(), delimiter=separador))

	def test_dias_em_portugues(self):
		self.passos("XBTUSD", (None, "43560.5"))
		h = self.historico(self.abrir(), 7)
		linhas = self.ler(h, "USD")
		self.assertEqual(linhas[0], ["Data", "Abertura", "Máxima", "Mínima", "Preço de fechamento", "Volume na Kraken"])
		self.assertEqual(len(h["dias"]), 7)
		self.assertEqual([l[0] for l in linhas[1:8]], [d["dia"].isoformat() for d in h["dias"]])
		self.assertEqual(linhas[1][1:5], ["43560,5"] * 4)
		self.assertEqual(linhas[8], [])
		self.assertEqual([l[0] for l in linhas[9:]], ["Histórico: Bitcoin", "Valores em USD",
			"A primeira linha ainda não terminou: o fechamento dela é o preço mais recente", "Market Data: Kraken"])

	def test_ingles_usa_ponto_e_virgula_so_entre_colunas(self):
		self.passos("XBTUSD", (None, "43560.5"))
		h = self.historico(self.abrir(), 7)
		sim.IDIOMA[0] = "en"
		self.addCleanup(sim.IDIOMA.__setitem__, 0, sim.IDIOMA_INICIAL)
		self.assertEqual(self.ler(h, "USD", ",")[1][1:5], ["43560.5"] * 4)

	def test_periodo_longo_e_conversao(self):
		h = self.historico(self.abrir("BRL"), 365)
		self.assertTrue(h["convertido"])
		linhas = self.ler(h, "BRL")
		notas = [l[0] for l in linhas[len(h["dias"]) + 2:]]
		self.assertIn("Cada linha vale por um período que começa na data dela", notas)
		self.assertTrue(any("Frankfurter" in n for n in notas), notas)
		self.assertEqual(notas[-1], "Market Data: Kraken")
		for l in linhas[1:len(h["dias"]) + 1]:
			for n in l[1:]:
				self.assertLessEqual(len(n.replace(",", "").strip("0")), 12, n)

	def test_numeros(self):
		self.assertEqual([exp._numero(v, ",") for v in (D("0.00001234"), D("1E+5"), D("40850.10"), D(1) / 3, None)],
			["0,00001234", "100000", "40850,1", "0,333333333333", ""])

	def test_so_a_kraken(self):
		s = self.abrir("EUR")
		self.assertEqual(exp.motivo_para_nao_exportar(self.historico(s, 7)), "")
		# CoinGecko, moeda comum, periodo sem dados e resposta que ainda nao veio.
		gecko = s._historico([{"dia": None}], 7, srv.INDISPONIVEL, "CoinGecko", 0, aproximado=True)
		self.assertIn("Kraken", exp.motivo_para_nao_exportar(gecko))
		moeda = self.historico(s, 7, {"tipo": "moeda", "id": "USD", "sigla": "USD", "nome": "Dólar"})
		self.assertIn("Kraken", exp.motivo_para_nao_exportar(moeda))
		self.assertTrue(exp.motivo_para_nao_exportar(s._historico([], 1825, srv.INDISPONIVEL, "Kraken", 0)))
		self.assertTrue(exp.motivo_para_nao_exportar(None))

	def test_arquivo(self):
		h = self.historico(self.abrir(), 30)
		self.assertEqual(exp.nome_do_arquivo("BTC", h, "USD"), "BTC-USD 30 dias.csv")
		self.assertEqual(exp.nome_do_arquivo('A/B:*?"', h, "USD"), "A_B____-USD 30 dias.csv")
		with tempfile.TemporaryDirectory() as pasta:
			caminho = os.path.join(pasta, "a.csv")
			exp.gravar(caminho, exp.texto("Bitcoin", h, "USD"))
			with open(caminho, "rb") as f:
				dados = f.read()
			self.assertTrue(dados.startswith(b"\xef\xbb\xbfData;"))
			self.assertNotIn(b"\r\r\n", dados)
			with self.assertRaises(OSError):
				exp.gravar(os.path.join(pasta, "nao existe", "a.csv"), "x")


if __name__ == "__main__":
	unittest.main()
