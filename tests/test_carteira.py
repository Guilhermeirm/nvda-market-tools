# -*- coding: utf-8 -*-
# Carteira de treino: disco e operacoes, com precos simulados. Rodar na raiz:
# py -m unittest discover -s tests -v
import os
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador  # noqa: E402,F401
import test_market  # noqa: E402
from test_market import BTC, cripto  # noqa: E402

from marketToolsLib import carteira as car, linhas, numeros as num  # noqa: E402

LIT = cripto("lighter", "LIT", "Lighter")  # sem par na Kraken, como em test_market
DIA = 86400


class Disco(unittest.TestCase):
	def test_ida_e_volta(self):
		c = {"moeda": "USD", "saldo": D("900.50"), "posicoes": {"bitcoin": {
			"item": BTC, "quantidade": D("0.012345"), "custo": D(500), "quando": 123.0}}}
		self.assertEqual(car.do_disco(car.para_disco(c)), c)

	def test_sem_carteira_e_none(self):
		self.assertIsNone(car.para_disco(None))
		self.assertIsNone(car.do_disco(None))
		self.assertIsNone(car.do_disco("nao e um dict"))

	def test_carteira_estragada_e_none(self):
		for estragada in (
				{"moeda": "USD", "saldo": "-5", "posicoes": {}},
				{"moeda": "XYZ", "saldo": "100", "posicoes": {}},
				{"saldo": "100", "posicoes": {}},
				{"moeda": "USD", "saldo": "abc", "posicoes": {}}):
			self.assertIsNone(car.do_disco(estragada), estragada)

	def test_posicao_estragada_e_ignorada_sem_derrubar_as_outras(self):
		c = car.do_disco({"moeda": "USD", "saldo": "100", "posicoes": {
			"bitcoin": {"item": BTC, "quantidade": "0.01", "custo": "500", "quando": 1.0},
			"quantidade_negativa": {"item": BTC, "quantidade": "-1", "custo": "500", "quando": 1.0},
			"sem_item": {"quantidade": "1", "custo": "1", "quando": 1.0}}})
		self.assertEqual(list(c["posicoes"]), ["bitcoin"])


class Base(test_market.Base):
	def iniciar(self, moeda="USD", preco="45700"):
		self.net.passos["XBTUSD"] = [(0, preco)]
		return self.servico(moeda)

	def preparar(self, s, item):
		"""Pede um preco novo da Kraken para esse par, como ao abrir a tela de comprar ou vender."""
		s.carteira.em_operacao = s.par(item)
		s.tique()


class Comprar(Base):
	def test_criar_e_comprar(self):
		s = self.iniciar()
		self.assertFalse(s.carteira.criada())
		s.carteira.criar(D(1000))
		self.assertTrue(s.carteira.criada())
		self.assertEqual(s.carteira.saldo(), D(1000))
		self.preparar(s, BTC)
		motivo, r = s.carteira.comprar(BTC, D(100), D(0))
		self.assertEqual(motivo, "")
		self.assertEqual(r["quantidade"], D(100) / D("45700"))
		self.assertEqual(r["preco"], D("45700"))
		self.assertEqual(r["total"], D(100))
		self.assertEqual(s.carteira.saldo(), D(900))
		self.assertEqual(len(s.carteira.posicoes()), 1)
		texto = linhas.texto_de_compra("Bitcoin", "BTC", "USD", r)
		self.assertIn("Comprou", texto)
		self.assertIn("45.700 dólares", texto)

	def test_compra_acumula_na_mesma_posicao_com_preco_medio(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(100), D(0))
		self.net.passos["XBTUSD"] = [(0, "91400")]  # dobrou
		self.hora[0] += 40  # mais que o intervalo, para o preco vencer e ser pedido de novo
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(100), D(0))
		self.assertEqual(len(s.carteira.posicoes()), 1)
		_id, p = s.carteira.posicoes()[0]
		self.assertEqual(p["custo"], D(200))
		self.assertEqual(p["quantidade"], D(100) / D("45700") + D(100) / D("91400"))

	def test_compra_com_taxa(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		self.preparar(s, BTC)
		motivo, r = s.carteira.comprar(BTC, D(100), D("0.1"))
		self.assertEqual(motivo, "")
		self.assertEqual(r["quantidade"], D(100) * D("0.9") / D("45700"))
		self.assertEqual(s.carteira.saldo(), D(900))  # a taxa sai da moeda recebida, nao do saldo

	def test_comprar_sem_carteira_recusa(self):
		s = self.iniciar()
		self.preparar(s, BTC)
		motivo, r = s.carteira.comprar(BTC, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Crie a carteira", motivo)

	def test_comprar_sem_saldo_suficiente_recusa(self):
		s = self.iniciar()
		s.carteira.criar(D(50))
		self.preparar(s, BTC)
		motivo, r = s.carteira.comprar(BTC, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("50,00 dólares", motivo)
		self.assertEqual(s.carteira.saldo(), D(50))  # nada mudou

	def test_comprar_sem_preco_novo_recusa(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		motivo, r = s.carteira.comprar(BTC, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Ainda não tenho o preço", motivo)

	def test_comprar_moeda_sem_par_na_kraken_recusa(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		motivo, r = s.carteira.comprar(LIT, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Lighter", motivo)

	def test_comprar_em_moeda_diferente_da_carteira_recusa(self):
		s = self.iniciar("USD")
		s.carteira.criar(D(1000))
		s.preferencias("EUR", s.dados.intervalo, s.dados.chave)
		self.assertTrue(s.carteira.moeda_diferente())
		motivo, r = s.carteira.comprar(BTC, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("outra moeda", motivo)


class Vender(Base):
	def _comprado(self, saldo="1000", mensal="100", preco="45700"):
		s = self.iniciar(preco=preco)
		s.carteira.criar(D(saldo))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(mensal), D(0))
		return s

	def test_vender_tudo(self):
		s = self._comprado()
		self.net.passos["XBTUSD"] = [(0, "91400")]  # dobrou: ganho
		self.hora[0] += 40  # mais que o intervalo, para o preco vencer e ser pedido de novo
		self.preparar(s, BTC)
		_id, p = s.carteira.posicoes()[0]
		motivo, r = s.carteira.vender("bitcoin", None, D(0))
		self.assertEqual(motivo, "")
		self.assertEqual(r["total"], D(200))
		self.assertEqual(r["ganho"], D(100))
		self.assertEqual(s.carteira.saldo(), D(1100))
		self.assertEqual(s.carteira.posicoes(), [])
		texto = linhas.texto_de_venda("Bitcoin", "BTC", "USD", r)
		self.assertIn("Vendeu", texto)
		self.assertIn("ganho de 100,00 dólares", texto)

	def test_vender_parte_mantem_preco_medio(self):
		s = self._comprado()
		_id, p = s.carteira.posicoes()[0]
		metade = p["quantidade"] / 2
		self.preparar(s, BTC)
		motivo, r = s.carteira.vender("bitcoin", metade, D(0))
		self.assertEqual(motivo, "")
		self.assertEqual(r["total"], D(50))
		self.assertEqual(r["ganho"], D(0))
		self.assertEqual(s.carteira.saldo(), D(950))
		_id, p = s.carteira.posicoes()[0]
		self.assertEqual(p["quantidade"], metade)
		self.assertEqual(p["custo"], D(50))

	def test_vender_mais_do_que_tem_recusa(self):
		s = self._comprado()
		_id, p = s.carteira.posicoes()[0]
		self.preparar(s, BTC)
		motivo, r = s.carteira.vender("bitcoin", p["quantidade"] * 2, D(0))
		self.assertIsNone(r)
		self.assertIn("BTC", motivo)
		self.assertEqual(len(s.carteira.posicoes()), 1)  # nada mudou

	def test_vender_moeda_que_nao_tem_recusa(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		motivo, r = s.carteira.vender("bitcoin", None, D(0))
		self.assertIsNone(r)

	def test_vender_sem_preco_novo_recusa(self):
		s = self._comprado()
		self.hora[0] += 200  # o preco pedido na compra venceu, e ninguem pediu outro
		motivo, r = s.carteira.vender("bitcoin", None, D(0))
		self.assertIsNone(r)
		self.assertIn("Ainda não tenho o preço", motivo)

	def test_vender_com_taxa(self):
		s = self._comprado()
		self.preparar(s, BTC)
		motivo, r = s.carteira.vender("bitcoin", None, D("0.1"))
		self.assertEqual(motivo, "")
		self.assertEqual(r["total"], D(100) * D("0.9"))


class CompararComUnica(Base):
	def _resultado(self, s, id_moeda="bitcoin"):
		saida = []
		s.comparar_posicao(id_moeda, lambda r, motivo: saida.append((r, motivo)))
		return saida[0]

	def test_compra_unica_que_teria_rendido_mais(self):
		s = self.iniciar(preco="100")
		s.carteira.criar(D(10000))
		t0 = self.hora[0]
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(1000), D(0))  # 10 BTC a 100
		self.hora[0] += 10 * DIA
		self.net.passos["XBTUSD"] = [(0, "100"), (t0 + 10 * DIA, "200")]
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(1000), D(0))  # mais 5 BTC, agora a 200: fica na mesma posicao
		self.hora[0] += 10 * DIA
		self.net.passos["XBTUSD"] = [(0, "100"), (t0 + 10 * DIA, "200"), (t0 + 20 * DIA, "400")]
		self.preparar(s, BTC)
		r, motivo = self._resultado(s)
		self.assertIsNone(motivo)
		self.assertEqual(r["custo"], D(2000))
		self.assertEqual(r["preco_na_data"], D(100))
		self.assertEqual(r["preco_agora"], D(400))
		self.assertEqual(r["valor_real"], D(6000))  # 15 BTC a 400
		self.assertEqual(r["resultado_hipotetico"], D(8000))  # 2000 / 100 * 400: comprar tudo de uma vez renderia mais

	def test_linha_campos(self):
		s = self.iniciar(preco="100")
		s.carteira.criar(D(10000))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(1000), D(0))
		self.hora[0] += 10 * DIA
		self.net.passos["XBTUSD"] = [(0, "100"), (self.hora[0], "400")]
		self.preparar(s, BTC)
		r, motivo = self._resultado(s)
		self.assertIsNone(motivo)
		linha = linhas.LinhaComparacaoUnica(r)
		self.assertEqual(linha.nome, "Bitcoin")
		campos = self.campos(linha)
		self.assertEqual(campos["curta"], linhas.texto_da_comparacao(r))
		self.assertEqual(campos["custo"], num.preco(D(1000), "USD"))
		self.assertEqual(campos["preco_na_data"], num.preco(D(100), "USD"))
		self.assertEqual(campos["preco_agora"], num.preco(D(400), "USD"))
		self.assertEqual(campos["resultado_hipotetico"], num.preco(D(4000), "USD"))
		self.assertEqual(campos["valor_real"], num.preco(D(4000), "USD"))
		self.assertIn("a mais", campos["diferenca"])  # preco_na_data igual ao preco real pago: diferenca zero, "a mais"

	def test_sem_posicao_recusa(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		r, motivo = self._resultado(s)
		self.assertIsNone(r)
		self.assertIn("não tem mais esta moeda", motivo)

	def test_sem_preco_novo_recusa(self):
		s = self.iniciar(preco="100")
		s.carteira.criar(D(10000))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(1000), D(0))
		self.hora[0] += 200  # o preco da compra venceu, e ninguem pediu outro
		r, motivo = self._resultado(s)
		self.assertIsNone(r)
		self.assertIn("Ainda não tenho o preço", motivo)


class RecomecarELinhas(Base):
	def test_recomecar_apaga_posicoes(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(100), D(0))
		s.carteira.recomecar(D(500))
		self.assertEqual(s.carteira.saldo(), D(500))
		self.assertEqual(s.carteira.posicoes(), [])

	def test_linha_saldo(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		linha = linhas.LinhaSaldo(s)
		self.assertEqual(linha.campos()[0][2], "1.000,00 dólares")

	def test_linha_posicao_campos(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(100), D(0))
		_id, p = s.carteira.posicoes()[0]
		linha = linhas.LinhaPosicao(s, "bitcoin", p)
		self.assertFalse(linha.pendente)  # o preco acabou de ser pedido, na compra
		campos = {c: v for c, _r, v in linha.campos()}
		self.assertEqual(campos["quantidade"], "%s BTC" % num.razao(p["quantidade"]))
		self.assertEqual(campos["custo"], num.preco(D(100), "USD"))  # quanto a pessoa pagou, nao o preco medio
		self.assertIn(campos["custo"], campos["curta"])  # a linha curta tambem fala o total pago
		self.assertIn("a mais do que você pagou", campos["ganho"])
		self.assertIn("estável", campos["ganho"])  # preco nao mudou desde a compra

	def test_linha_posicao_sem_preco_novo(self):
		s = self.iniciar()
		s.carteira.criar(D(1000))
		self.preparar(s, BTC)
		s.carteira.comprar(BTC, D(100), D(0))
		self.hora[0] += 1000  # o preco pedido na compra ja venceu
		_id, p = s.carteira.posicoes()[0]
		linha = linhas.LinhaPosicao(s, "bitcoin", p)
		self.assertTrue(linha.pendente)
		campos = {c: v for c, _r, v in linha.campos()}
		self.assertEqual(campos["valor"], "consultando")


if __name__ == "__main__":
	unittest.main()
