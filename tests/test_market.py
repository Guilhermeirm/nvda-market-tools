# -*- coding: utf-8 -*-
# Rodar na raiz:  py -m unittest discover -s tests -v
import datetime as dt
import io
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from decimal import Decimal as D
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador as sim  # noqa: E402

from marketToolsLib import calculos as calc, dados, fontes, informacoes as inf, linhas, moedas, numeros as num, rede, textos  # noqa: E402
from marketToolsLib import servico as srv  # noqa: E402

logging.getLogger("marketTools").setLevel(logging.CRITICAL)


def cripto(id_, sigla=None, nome=None):
	return {"tipo": "cripto", "id": id_, "sigla": sigla or id_.upper(), "nome": nome or id_.title()}


BTC, ETH, OKB = cripto("bitcoin", "BTC"), cripto("ethereum", "ETH"), cripto("okb", "OKB", "OKB")


class Base(unittest.TestCase):
	def setUp(self):
		sim.IDIOMA[0] = "pt_BR"
		self.pasta = tempfile.TemporaryDirectory()
		self.addCleanup(self.pasta.cleanup)
		self.hora = [time.time()]
		self.net = sim.Internet(lambda: self.hora[0])
		p = mock.patch.object(rede, "baixar_json", self.net)
		p.start()
		self.addCleanup(p.stop)
		p = mock.patch.object(rede.Ritmo, "esperar", lambda s: None)
		p.start()
		self.addCleanup(p.stop)
		self.avisos = []

	def servico(self, moeda="EUR", favoritos=()):
		d = dados.Dados(os.path.join(self.pasta.name, "x", "dados.json"))
		d.moeda, d.favoritos = moeda, [dict(f) for f in favoritos]
		return srv.Servico(d, lambda f, *a: f(*a), self.avisos.append, lambda: self.hora[0], sim.FilaImediata)

	def campos(self, linha):
		return {c: v for c, _r, v in linha.campos()}


class Numeros(Base):
	def test_precos(self):
		for valor, esperado in [("40850.4", "40.850 euros"), ("1260.77", "1.260,77 euros"), ("0.9378", "0,9378 euro"),
				("0.00001234", "0,00001234 euro"), ("1.5", "1,50 euro"), ("2", "2,00 euros"), ("0.5", "0,50 euro"),
				("0.99999", "1,00 euro"), ("0.0000000004321", "0,0000000004321 euro")]:
			self.assertEqual(num.preco(D(valor), "EUR"), esperado)

	def test_ingles(self):
		sim.IDIOMA[0] = "en"
		self.assertEqual(num.numero(D("1234.5"), 2), "1,234.50")
		self.assertEqual(num.ler("1,234"), D(1234))
		self.assertEqual(num.ler("1.5"), D("1.5"))

	def test_grande_e_variacao(self):
		self.assertEqual(num.grande(D("1200000000000"), "EUR"), "1,2 trilhão de euros")
		self.assertEqual(num.grande(D("18200000000"), "EUR"), "18,2 bilhões de euros")
		self.assertEqual(num.variacao(D("-3.41")), "caiu 3,4%")
		self.assertEqual(num.variacao(D("0.04")), "estável")

	def test_trimestre_e_ano(self):
		self.assertEqual(num.trimestre(dt.date(2026, 11, 7)), "outubro a dezembro de 2026")
		self.assertEqual(num.trimestre(dt.date(2026, 1, 15)), "janeiro a março de 2026")
		self.assertEqual(num.ano(dt.date(2026, 11, 7)), "2026")

	def test_ler(self):
		for texto, esperado in [("12,50", "12.50"), ("12.50", "12.50"), ("1.234", "1234"), ("1.234,5", "1234.5"),
				("1,234.5", "1234.5"), ("0.005", "0.005"), (",5", "0.5"), ("100", "100"), ("1.000.000", "1000000"), ("5,", "5")]:
			self.assertEqual(num.ler(texto), D(esperado), texto)
		for texto in ("", "abc", "1,2,3", "-5", ".", "1e5", "1.2.3,4,5", None):
			self.assertIsNone(num.ler(texto), texto)


class Tabela(Base):
	def test_tabela_do_pacote(self):
		t = moedas.carregar_tabela()
		self.assertEqual(len(t), 75)
		self.assertEqual(sum("EUR" in k for k in t.values()), 63)
		self.assertNotIn("lighter", t)

	def test_sigla_repetida_e_recusada(self):
		pares = fontes.Kraken().pares()
		precos = fontes.Kraken().ticker(["LITEUR", "LITUSD", "NOVAEUR", "NOVAUSD", "DUSDEUR", "DUSDUSD"])
		self.assertIsNone(moedas.conferir("LIT", {"EUR": D("2.31"), "USD": D("2.46")}, pares, precos))
		ok = moedas.conferir("NOVA", {"EUR": D("3.01"), "USD": D("3.21")}, pares, precos)
		self.assertEqual(ok["EUR"]["pedido"], "NOVAEUR")
		# Um par bate e o outro nao: recusa.
		self.assertIsNone(moedas.conferir("NOVA", {"EUR": D("3.01"), "USD": D("9")}, pares, precos))
		# Moeda que vale 1 dolar: o preco nao prova nada.
		self.assertIsNone(moedas.conferir("DUSD", {"EUR": D("0.9378"), "USD": D("1")}, pares, precos))

	def test_favoritar_lit_fica_na_coingecko(self):
		s = self.servico()
		s.tique()
		s.alternar_favorito(cripto("lighter", "LIT", "Lighter"))
		f = s.favoritos[0]
		self.assertNotIn("kraken", f)
		ficha = s.ficha(f)
		self.assertEqual((ficha["cotacao"].fonte, ficha["cotacao"].valor), ("CoinGecko", D("2.31")))

	def test_favoritar_moeda_nova_conferida(self):
		s = self.servico()
		s.alternar_favorito(cripto("nova", "NOVA", "Nova"))
		self.assertIn("EUR", s.favoritos[0]["kraken"])
		s.tique()
		self.assertEqual(s.ficha(s.favoritos[0])["cotacao"].fonte, "Kraken")

	def test_nome_falavel(self):
		self.assertEqual(moedas.nome_falavel("币安人生 (BinanceLife)", "币安人生", "x"), "BinanceLife")
		self.assertEqual(moedas.nome_falavel("币安", "BNX", "x"), "BNX")
		self.assertEqual(moedas.nome_falavel("币安", "币", "moeda-x"), "moeda x")
		self.assertEqual(moedas.nome_falavel("Gató 2", "G", "x"), "Gató 2")


class Variacoes(Base):
	def test_par_direto(self):
		s = self.servico("EUR", [BTC])
		s.tique()
		f = s.ficha(BTC)
		self.assertAlmostEqual(float(f["var24"]), (40850 / 42288 - 1) * 100, 6)
		self.assertAlmostEqual(float(f["var7"]), (40850 / 42500 - 1) * 100, 6)
		self.assertEqual(f["max24"], D(40850) * 102 / 100)

	def test_convertida_usa_o_cambio_daquele_dia(self):
		# OKB so tem par em dolar: 50 agora e 55 ha 7 dias; o euro valia 1,0663 e 1,10.
		s = self.servico("EUR", [OKB])
		s.tique()
		f = s.ficha(OKB)
		self.assertAlmostEqual(float(f["cotacao"].valor), 50 / 1.0663, 6)
		self.assertEqual(f["cotacao"].tipo, srv.CONVERTIDA)
		certo = ((50 / 1.0663) / (55 / 1.10) - 1) * 100
		errado = (50 / 55 - 1) * 100  # variacao em dolar para um preco em euro
		self.assertAlmostEqual(float(f["var7"]), certo, 6)
		self.assertGreater(abs(certo - errado), 2)
		self.assertIn("câmbio entre euro e dólar da Kraken", self.campos(linhas.linha_de(s, OKB))["fonte"])

	def test_real_usa_frankfurter(self):
		s = self.servico("BRL", [BTC])
		s.tique()
		f = s.ficha(BTC)
		self.assertAlmostEqual(float(f["cotacao"].valor), 43560 * 5.80, 4)
		self.assertAlmostEqual(float(f["var7"]), (43560 * 5.80 / (45000 * 5.0) - 1) * 100, 4)
		self.assertIn("cripto ao vivo, câmbio da Frankfurter de", self.campos(linhas.linha_de(s, BTC))["fonte"])

	def test_nunca_usa_os_7_dias_prontos_da_coingecko(self):
		s = self.servico()
		s.tique()
		f = s.ficha(s.item_cripto("lighter"))
		self.assertEqual(f["var7"], srv.NAO_CALCULADO)
		self.assertFalse([u for u in self.net.pedidos if "7d" in u or "sparkline" in u])

	def test_sete_dias_a_pedido(self):
		s = self.servico()
		s.tique()
		item = s.item_cripto("lighter")
		self.assertFalse([u for u in self.net.pedidos if "market_chart" in u])
		s.calcular_semana(item, lambda erro: self.assertIsNone(erro))
		self.assertAlmostEqual(float(s.ficha(item)["var7"]), -20.0, 6)

	def test_lista_em_segundo_plano_comeca_perto_do_foco(self):
		s = self.servico()
		s.tique()
		antes = len(self.net.pedidos)
		self.assertEqual(s.ficha(s.item_cripto("ethereum"))["var7"], srv.CALCULANDO)
		s.aba, s.vizinhanca = "criptos", lambda: [s.item_cripto(i) for i in ("ethereum", "bitcoin")]
		s.ao_mudar = s.mudou_tela
		s.tique()
		pares = [u.split("pair=")[1].split("&")[0] for u in self.net.pedidos[antes:] if "OHLC" in u]
		self.assertEqual([p for p in pares if p != "EURUSD"], ["ETHEUR", "XBTEUR"])
		self.assertAlmostEqual(float(s.ficha(s.item_cripto("ethereum"))["var7"]), (1260.77 / 1284 - 1) * 100, 6)

	def test_buraco_nos_dados_nao_vira_numero(self):
		velas = [(0, D(1), D(1), D(1), D(2), D(1)), (3600 * 50, D(9), D(9), D(9), D(9), D(1))]
		self.assertEqual(calc.valor_em(velas, 3600), D(2))
		self.assertIsNone(calc.valor_em(velas, 3600 * 20))
		self.assertIsNone(calc.taxa_em([("2026-01-01", D(1))], "2026-01-20"))
		self.assertEqual(calc.taxa_em([("2026-01-02", D(1)), ("2026-01-05", D(2))], "2026-01-04")[1], D(1))


class AbaCriptos(Base):
	def abrir(self, moeda="EUR", favoritos=()):
		s = self.servico(moeda, favoritos)
		s.aba, s.ao_mudar = "criptos", s.mudou_tela
		s.vizinhanca = lambda: [s.item_cripto(i) for i in s.maiores]
		s.tique()  # chega a lista das 100
		self.hora[0] += 1
		s.tique()  # agora ja se sabe o que pedir a Kraken
		return s

	def curta(self, s, id_):
		return self.campos(linhas.LinhaCripto(s, s.item_cripto(id_)))["curta"]

	def test_preco_novo_em_ate_35_segundos(self):
		s = self.abrir()
		self.assertEqual(self.curta(s, "bitcoin"), "40.850 euros, caiu 3,4%")
		self.net.kraken["XBTEUR"] = ("XXBTZEUR", "41500", "42288", "42500")
		segundos = 0
		while "41.500" not in self.curta(s, "bitcoin"):
			self.hora[0] += 1
			segundos += 1
			self.assertLessEqual(segundos, 35)
			s.tique()
		self.assertGreaterEqual(segundos, 25)

	def test_uma_consulta_para_lista_e_favoritos(self):
		s = self.abrir(favoritos=[BTC, OKB])
		n = len(self.net.pedidos)
		self.hora[0] += 31
		s.tique()
		pedidos = [u.split("pair=")[1] for u in self.net.pedidos[n:] if "Ticker" in u]
		self.assertEqual(pedidos, ["ETHEUR,EURUSD,OKBUSD,XBTEUR"])

	def iguais(self, s, item):
		"""As linhas das duas abas, campo por campo, e o que o espaco e o atalho falam."""
		a, b = linhas.linha_de(s, s.favorito("cripto", item["id"])), linhas.LinhaCripto(s, s.item_cripto(item["id"]))
		self.assertEqual(a.campos(), b.campos())
		self.assertEqual([a.falar_agora(c[0]) for c in a.campos()], [b.falar_agora(c[0]) for c in b.campos()])
		self.assertIn(linhas.texto_inicial(b), linhas.fala_dos_favoritos(s))
		return s.ficha(item)["cotacao"]

	def test_mesma_cotacao_nas_duas_abas_sempre(self):
		# Passo a passo, com cada resposta chegando separada, e em todas as moedas padrao.
		for moeda in ("EUR", "USD", "BRL"):
			with self.subTest(moeda=moeda):
				fila, fontes_vistas = [], []
				s = self.servico(moeda, [BTC, OKB, cripto("lighter", "LIT", "Lighter")])
				s._filas = {n: mock.Mock(pedir=lambda p, tarefa, fim: fila.append((tarefa, fim))) for n in s._filas}
				s.vizinhanca = lambda: [s.item_cripto(i) for i in s.maiores]
				for segundo in range(150):
					s.aba = "criptos" if segundo // 20 % 2 else "favoritos"
					if segundo == 60:
						self.net.kraken["XBTEUR"] = ("XXBTZEUR", "41500", "42288", "42500")
						self.net.kraken["XBTUSD"] = ("XXBTZUSD", "44100", "45094", "45000")
					s.tique()
					if fila:
						tarefa, fim = fila.pop(0)
						fim(tarefa(), None)
					if s.maiores:
						for item in (BTC, OKB, cripto("lighter")):
							c = self.iguais(s, item)
							if item is BTC and c and c.fonte not in fontes_vistas[-1:]:
								fontes_vistas.append(c.fonte)
					self.hora[0] += 1
				# Uma passagem so, da CoinGecko para a Kraken, e sem voltar.
				self.assertIn(fontes_vistas, (["CoinGecko", "Kraken"], ["Kraken"]))

	def test_criptos_usa_o_favorito_desde_o_inicio(self):
		s = self.servico("EUR", [BTC])
		s.tique()
		antes = linhas.linha_de(s, BTC).campos()
		self.assertIn("Kraken", antes[-1][2])
		n = len(self.net.pedidos)
		self.net.kraken["XBTEUR"] = ("XXBTZEUR", "41500", "42288", "42500")
		self.hora[0] += 5
		s.aba, s.vizinhanca = "criptos", lambda: [s.item_cripto(i) for i in s.maiores]
		s.tique()
		# Entrar na aba nao troca o preco que a pessoa acabou de ouvir...
		self.assertEqual(linhas.LinhaCripto(s, s.item_cripto("bitcoin")).campos(), antes)
		self.assertNotIn("XBTEUR", next(u for u in self.net.pedidos[n:] if "Ticker" in u))
		# ...e na hora certa ele muda nas duas.
		self.hora[0] += 26
		s.tique()
		self.assertIn("41.500", self.iguais(s, BTC) and self.curta(s, "bitcoin"))

	def test_par_que_nao_responde_nao_e_pedido_sem_parar(self):
		del self.net.kraken["ETHEUR"]
		s = self.abrir()
		n = len(self.net.pedidos)
		for _i in range(10):
			self.hora[0] += 1
			s.tique()
		self.assertFalse([u for u in self.net.pedidos[n:] if "Ticker" in u])

	def test_so_com_a_aba_aberta(self):
		s = self.servico()
		s.tique()
		self.hora[0] += 31
		s.tique()
		self.assertFalse([u for u in self.net.pedidos if "kraken" in u])

	def test_no_maximo_50_por_consulta(self):
		with mock.patch.object(fontes.Kraken, "_ticker", return_value={}) as t:
			fontes.Kraken().ticker(["P%d" % i for i in range(76)])
		self.assertEqual([len(c.args[0]) for c in t.call_args_list], [50, 26])

	def test_nunca_mistura_fontes(self):
		# Preco da Kraken chegou, mas as 24 horas nao: os dois ficam da CoinGecko.
		self.net.kraken["ETHEUR"] = ("XETHZEUR", "1290", "1297", "1284")
		self.net.cair = {"OHLC": "tempo"}
		s = self.abrir()
		self.assertIn("XETHZEUR", s.ticker)
		f = s.ficha(s.item_cripto("ethereum"))
		self.assertEqual((f["cotacao"].fonte, f["cotacao"].valor, f["var24"]), ("CoinGecko", D(1261), D("-2.8")))
		self.assertFalse(f["na_kraken"])
		self.net.cair = {}
		self.hora[0] += 61
		s.tique()
		f = s.ficha(s.item_cripto("ethereum"))
		self.assertEqual(f["cotacao"].fonte, "Kraken")
		self.assertAlmostEqual(float(f["var24"]), (1290 / 1297 - 1) * 100, 6)
		self.assertTrue(f["na_kraken"])

	def test_kraken_para_e_volta_para_coingecko(self):
		s = self.abrir()
		self.net.cair = {"kraken": "tempo"}
		for _i in range(150):
			self.hora[0] += 1
			s.tique()
		f = s.ficha(s.item_cripto("bitcoin"))
		self.assertEqual((f["cotacao"].fonte, f["var24"]), ("CoinGecko", D("-3.41")))

	def test_convertida_sem_horas_novas_nao_diz_maxima(self):
		s = self.abrir()
		f = s.ficha(s.item_cripto("okb"))
		self.assertEqual(f["cotacao"].tipo, srv.CONVERTIDA)
		self.assertIsInstance(f["max24"], D)
		self.hora[0] += 3000
		for t in s.ticker.values():
			t["consultado"] = self.hora[0]
		self.assertEqual(s.ficha(s.item_cripto("okb"))["max24"], srv.CALCULANDO)

	def test_espaco_diz_fonte_e_horario_da_informacao(self):
		s = self.abrir()
		l = linhas.LinhaCripto(s, s.item_cripto("bitcoin"))
		hora = num.momento(self.hora[0], self.hora[0])
		self.assertEqual(l.falar_agora("curta"), "Bitcoin, 40.850 euros, caiu 3,4%. Kraken, consultada às " + hora)
		self.assertEqual(l.falar_agora("var7"), "Bitcoin, em 7 dias: caiu 3,9%. Kraken, consultada às " + hora)
		self.assertTrue(l.falar_agora("posicao").endswith("ranking da CoinGecko: 1. CoinGecko, consultada às " + hora))
		self.assertEqual(l.falar_agora("fonte").count("Kraken"), 1)
		l = linhas.LinhaCripto(s, s.item_cripto("lighter"))
		self.assertIn("CoinGecko, preço das", l.falar_agora("curta"))
		self.assertEqual(l.falar_agora("var7"), "Lighter, em 7 dias: não calculado")
		self.assertIn("Frankfurter", linhas.LinhaMoeda(s, "USD").falar_agora("curta"))

	def test_custo_de_redesenhar(self):
		# Pior caso: 100 linhas convertidas, em real. Nao pode travar a fala.
		s = self.abrir("BRL")
		l = linhas.LinhaCripto(s, s.item_cripto("bitcoin"))
		inicio = time.perf_counter()
		for _i in range(100):
			l.campos()
		self.assertLess(time.perf_counter() - inicio, 0.5)


class Falhas(Base):
	def test_aviso_so_na_terceira_e_uma_vez(self):
		s = self.servico("EUR", [BTC])
		s.tique()
		self.net.cair = {"http": "conexao"}
		for passo in range(12):
			self.hora[0] += 700
			s.tique()
			if passo < 2:
				self.assertEqual(self.avisos, [])
		self.assertEqual(len(self.avisos), 1)
		self.net.cair = {}
		self.hora[0] += 700
		s.tique()
		self.assertEqual(len(self.avisos), 2)
		self.assertIn("voltou a responder", self.avisos[1])

	def test_espera_crescente(self):
		s = self.servico("EUR", [BTC])
		self.net.cair = {"kraken": "conexao"}
		esperas = []
		for _i in range(5):
			s.tique()
			esperas.append(s._saude["kraken"]["bloqueada_ate"] - self.hora[0])
			n = len(self.net.pedidos)
			s.tique()
			self.assertEqual([u for u in self.net.pedidos[n:] if "kraken" in u], [])
			self.hora[0] += esperas[-1] + 1
		self.assertEqual(esperas, sorted(esperas))
		self.assertGreater(esperas[-1], esperas[0])

	def test_preco_velho_vem_com_horario_e_sem_variacao(self):
		s = self.servico("EUR", [BTC])
		s.tique()
		self.net.cair = {"http": "conexao"}
		self.hora[0] += 3600
		s.tique()
		curta = self.campos(linhas.linha_de(s, BTC))["curta"]
		self.assertIn("40.850 euros às ", curta)
		self.assertNotIn("caiu", curta)

	def test_sem_internet_usa_o_guardado(self):
		s = self.servico("EUR", [BTC])
		s.tique()
		s.dados.gravar()
		self.net.cair = {"http": "conexao"}
		d = dados.Dados(s.dados.caminho)
		s2 = srv.Servico(d, lambda f, *a: f(*a), self.avisos.append, lambda: self.hora[0], sim.FilaImediata)
		s2.preparar_favoritos(lambda erro: self.assertEqual(erro.tipo, "conexao"))
		fala = linhas.fala_dos_favoritos(s2, rede.ErroFonte("conexao"))
		self.assertIn("Não consegui atualizar tudo. Bitcoin, 40.850 euros às", fala)

	def test_kraken_fora_do_ar_usa_coingecko_e_diz(self):
		self.net.cair = {"kraken": "conexao"}
		s = self.servico("EUR", [BTC])
		s.tique()
		f = self.campos(linhas.linha_de(s, BTC))
		self.assertIn("40.852 euros, caiu 3,4%", f["curta"])
		self.assertIn("CoinGecko", f["fonte"])

	def test_erro_da_kraken_com_http_200(self):
		with mock.patch.object(rede, "baixar_json", lambda *a: {"error": ["EAPI:Rate limit exceeded"], "result": {}}):
			with self.assertRaises(rede.ErroFonte) as e:
				fontes.Kraken().ticker(["XBTEUR"])
		self.assertEqual(e.exception.tipo, "limite")

	def test_um_par_morto_nao_derruba_os_outros(self):
		r = fontes.Kraken().ticker(["XBTEUR", "MORTOEUR", "ETHEUR"])
		self.assertEqual(set(r), {"XXBTZEUR", "XETHZEUR"})

	def test_compra_e_venda_do_preco(self):
		# "b" e o preco de quem compra: ao vender, e o que eu recebo. "a" e o de quem vende:
		# ao comprar, e o que eu pago.
		p = {"c": ["100", "1"], "b": ["99", "1"], "a": ["101", "1"], "h": ["1", "102"], "l": ["1", "98"],
			"v": ["1", "10"], "p": ["1", "100"]}
		r = fontes.Kraken._preco(p)
		self.assertEqual((r["compra"], r["venda"]), (D("99"), D("101")))

	def test_resposta_estranha(self):
		for lixo in ({}, [], None, {"error": []}, {"error": [], "result": []}):
			with mock.patch.object(rede, "baixar_json", lambda *a, lixo=lixo: lixo):
				with self.assertRaises(rede.ErroFonte):
					fontes.Kraken().ticker(["XBTEUR"])


class Rede(unittest.TestCase):
	def _com(self, erro):
		with mock.patch("urllib.request.urlopen", side_effect=erro):
			with self.assertRaises(rede.ErroFonte) as e:
				rede.baixar_json("https://exemplo.test/x", {"x-cg-demo-api-key": "SEGREDO"})
		self.assertNotIn("SEGREDO", str(e.exception))
		return e.exception

	def test_tipos_de_erro(self):
		import socket
		import ssl
		u = urllib.error.URLError
		self.assertEqual(self._com(u(socket.gaierror(11001, "getaddrinfo failed"))).tipo, "conexao")
		self.assertEqual(self._com(u(TimeoutError("timed out"))).tipo, "tempo")
		self.assertEqual(self._com(TimeoutError()).tipo, "tempo")
		self.assertEqual(self._com(u(ssl.SSLCertVerificationError("x"))).tipo, "certificado")
		for codigo, tipo in ((429, "limite"), (401, "chave"), (404, "inexistente"), (500, "http")):
			e = self._com(urllib.error.HTTPError("https://exemplo.test/x", codigo, "m", {"Retry-After": "30"}, io.BytesIO()))
			self.assertEqual(e.tipo, tipo)
		self.assertEqual(e.espera, 0)

	def _corpo(self, corpo):
		r = mock.MagicMock()
		r.__enter__.return_value.read.return_value = corpo
		return mock.patch("urllib.request.urlopen", return_value=r)

	def test_decimal_e_invalidos(self):
		with self._corpo(b'{"a": 0.000012345678901234567}'):
			self.assertEqual(rede.baixar_json("https://e.test")["a"], D("0.000012345678901234567"))
		for lixo in (b"<html>", b'{"a": NaN}', b"\xff\xfe"):
			with self._corpo(lixo), self.assertRaises(rede.ErroFonte) as e:
				rede.baixar_json("https://e.test")
			self.assertEqual(e.exception.tipo, "resposta")

	def test_ritmo(self):
		relogio, dormidas = [0.0], []

		def dormir(s):
			dormidas.append(s)
			relogio[0] += s
		r = rede.Ritmo(1, 1.1, relogio=lambda: relogio[0], dormir=dormir)
		r.esperar()
		r.esperar()
		self.assertAlmostEqual(dormidas[0], 1.1)
		r = rede.Ritmo(2, 60, relogio=lambda: relogio[0], dormir=dormir)
		r.esperar()
		r.esperar()
		with self.assertRaises(rede.ErroFonte) as e:
			r.esperar()
		self.assertEqual(e.exception.tipo, "limite")

	def test_fila_fora_da_thread_principal_e_com_prioridade(self):
		ordem, pronto, livre = [], threading.Event(), threading.Event()
		ex = rede.Executor("t", lambda f, *a: f(*a))
		ex.pedir(0, lambda: livre.wait(5), lambda r, e: None)
		ex.pedir(9, lambda: ordem.append("fundo"), lambda r, e: pronto.set())
		ex.pedir(0, lambda: ordem.append(threading.current_thread().name), lambda r, e: None)
		livre.set()
		self.assertTrue(pronto.wait(5))
		self.assertEqual(ordem, ["marketTools.t", "fundo"])
		erros = []
		pronto.clear()
		ex.pedir(0, lambda: 1 / 0, lambda r, e: (erros.append(e.tipo), pronto.set()))
		pronto.wait(5)
		self.assertEqual(erros, ["resposta"])
		ex.encerrar()


class Disco(Base):
	def test_nada_da_coingecko_vai_para_o_disco(self):
		s = self.servico("EUR", [BTC, cripto("lighter", "LIT", "Lighter")])
		s.tique()
		s.dados.gravar()
		with open(s.dados.caminho, encoding="utf-8") as f:
			d = json.load(f)
		self.assertEqual(list(d["precos"]), ["bitcoin"])
		self.assertEqual(set(d), {"moeda", "intervalo", "chave", "falar_foco", "minima", "som", "informacoes", "favoritos", "precos",
			"taxas", "alertas", "disparos", "carteira"})
		self.assertEqual(set(d["favoritos"][1]), {"tipo", "id", "sigla", "nome"})

	def test_arquivo_estragado(self):
		caminho = os.path.join(self.pasta.name, "d.json")
		with open(caminho, "w") as f:
			f.write("{quebrado")
		d = dados.Dados(caminho)
		self.assertEqual((d.moeda, d.favoritos), ("", []))
		self.assertTrue(os.path.exists(caminho + ".com_erro"))

	def test_chave_nao_aparece_no_registro(self):
		s = self.servico()
		s.preferencias("EUR", 30, "SEGREDO")
		self.net.cair = {"coingecko": "chave"}
		with self.assertLogs("marketTools", "DEBUG") as registro:
			s.tique()
		self.assertIn("source=CoinGecko error=chave", "\n".join(registro.output))
		self.assertNotIn("SEGREDO", "\n".join(registro.output))
		self.assertIn({"x-cg-demo-api-key": "SEGREDO"}, self.net.cabecalhos)


class MoedasEHistorico(Base):
	def test_moedas(self):
		s = self.servico()
		s.aba, s.ao_mudar = "moedas", s.mudou_tela
		s.tique()
		f = self.campos(linhas.LinhaMoeda(s, "USD"))
		self.assertIn("0,9378 euro, referência de ", f["curta"])
		self.assertEqual(f["inverso"], "1,0663 dólar")
		self.assertIn("1 dólar vale 6,1234 reais", f["ptax"])
		self.assertIn("boletim de fechamento", f["ptax"])
		self.assertIn("1 euro vale 6,1234 reais", self.campos(linhas.LinhaMoeda(s, "BRL"))["ptax"])
		self.assertIn("não tem valor oficial", self.campos(linhas.LinhaMoeda(s, "CLP"))["ptax"])

	def test_ptax_volta_ao_ultimo_dia_util(self):
		r = fontes.BancoCentral().ptax("EUR", dt.date(2026, 12, 13))  # domingo
		self.assertEqual((r["data"], r["hora"], r["venda"]), ("2026-12-11", "13:09", D("6.1234")))

	def test_converter(self):
		s = self.servico()
		s.tique()
		v, data = s.converter(D(100), "USD", "BRL")
		self.assertEqual(v, D(580))
		v, data = s.converter(D(100), "EUR", "BRL")
		self.assertAlmostEqual(float(v), 100 / 0.9378 * 5.8, 6)

	def _historico(self, s, item, periodo=7):
		saida = []
		s.historico(item, periodo, lambda r, e, f: saida.append((r, e, f)))
		return saida[0]

	def test_historico(self):
		s = self.servico()
		s.tique()
		r, erro, _f = self._historico(s, BTC)
		self.assertIsNone(erro)
		self.assertEqual(len(r["dias"]), 7)
		self.assertTrue(r["dias"][0]["hoje"])
		texto = linhas.resumo_do_historico("Bitcoin", r, "EUR")
		self.assertIn("em 7 dias, Bitcoin caiu 3,9%", texto)
		self.assertEqual([c for c, _r, _v in linhas.LinhaDia(r["dias"][1], "EUR", r).campos()],
			["curta", "abertura", "maxima", "minima", "volume"])
		r, erro, _f = self._historico(s, s.item_cripto("lighter"))
		self.assertTrue(r["aproximado"])
		self.assertEqual(self.campos(linhas.LinhaDia(r["dias"][1], "EUR", r))["volume"], "não disponível")
		self.assertIn("aproximadas", linhas.resumo_do_historico("L", r, "EUR"))
		r, erro, _f = self._historico(s, {"tipo": "moeda", "id": "USD"})
		self.assertTrue(4 <= len(r["dias"]) <= 6)
		linhas.resumo_do_historico("Dólar", r, "EUR")

	def test_historico_sem_internet(self):
		s = self.servico()
		self.net.cair = {"http": "conexao"}
		r, erro, fonte = self._historico(s, BTC)
		self.assertEqual((r, erro.tipo, fonte), (None, "conexao", "Kraken"))

	def test_falar_favoritos(self):
		s = self.servico("EUR", [BTC, ETH, {"tipo": "moeda", "id": "USD", "sigla": "USD", "nome": "Dólar americano"}])
		fim = []
		s.preparar_favoritos(fim.append)
		self.assertEqual(fim, [None])
		fala = linhas.fala_dos_favoritos(s)
		self.assertTrue(fala.startswith("Bitcoin, 40.850 euros, caiu 3,4%. Ethereum, 1.260,77 euros, caiu 2,8%. Dólar americano, 0,9378"), fala)
		n = len(self.net.pedidos)
		s.preparar_favoritos(fim.append)
		self.assertEqual(len(self.net.pedidos), n)

	def test_trocar_moeda(self):
		s = self.servico("EUR", [BTC])
		s.tique()
		s.preferencias("USD", 30, "")
		self.assertEqual(s.mercado, {})
		s.tique()
		self.assertEqual(s.ficha(BTC)["cotacao"].valor, D(43560))


class Textos(Base):
	def test_traducao_iniciada_em_cada_modulo(self):
		for pasta in ("globalPlugins", "marketToolsLib"):
			for nome in os.listdir(os.path.join(sim.RAIZ, pasta)):
				if nome.endswith(".py"):
					with open(os.path.join(sim.RAIZ, pasta, nome), encoding="utf-8") as f:
						codigo = f.read()
					if re.search(r'(?<!\w)_\(', codigo):
						self.assertIn("\naddonHandler.initTranslation()\n", codigo, nome)

	def test_todas_as_moedas_e_termos(self):
		for id_ in moedas.carregar_tabela():
			self.assertIn("Outros termos", textos.explicar(cripto(id_), "volume"))
		for m in fontes.FIAT:
			textos.explicar({"tipo": "moeda", "id": m, "sigla": m, "nome": moedas.NOMES[m]}, "ptax")

	def test_cada_informacao_tem_explicacao(self):
		s = self.servico("EUR", [BTC])
		explicadas = [c for t in textos.TERMOS for c in ([t[0]] if isinstance(t[0], str) else t[0])]
		self.assertEqual(sorted(explicadas), sorted(inf.CODIGOS))
		self.assertEqual([c[0] for c in linhas.LinhaMoeda(s, "USD").campos()], [t[0] for t in textos.TERMOS_MOEDA])


if __name__ == "__main__":
	unittest.main()
