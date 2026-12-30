# -*- coding: utf-8 -*-
# A 0.3: periodos, medias, historicos, porcentagem, comparacao e escolha das informacoes.
# Os valores esperados foram calculados a mao e estao escritos como numeros.
import datetime as dt
import json
import os
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador  # noqa: E402,F401
import test_alertas  # noqa: E402
from test_market import BTC, ETH, OKB, cripto  # noqa: E402

from marketToolsLib import (alertas as ale, calculos as calc, dados, informacoes as inf, linhas,  # noqa: E402
	moedas, rede, servico as srv)

MIN, HORA, DIA = 60, 3600, 86400
AGORA = dt.datetime(2026, 12, 17, 14, 30, 20, tzinfo=dt.timezone.utc).timestamp()  # uma quinta-feira
MEIA_NOITE = AGORA // DIA * DIA


class Base(test_alertas.Base):
	def setUp(self):
		super().setUp()
		self.hora[0] = AGORA

	def abrir(self, moeda="USD", favoritos=(BTC,), mostrar=()):
		s = self.servico(moeda, favoritos)
		for i in s.dados.informacoes:
			i[1] = i[1] or i[0] in mostrar
		s.aba, s.ao_mudar = "favoritos", s.mudou_tela
		s.vizinhanca = lambda: [f for f in s.favoritos if f["tipo"] == "cripto"]
		for _i in range(4):
			s.tique()
			self.hora[0] += 1
		self.hora[0] = AGORA
		return s

	def passos(self, pedido, *passos):
		"""(dias atras, preco), do mais antigo para o mais novo."""
		self.net.passos[pedido] = [(AGORA - d * DIA if d is not None else 0, p) for d, p in passos]

	def intervalos(self):
		return [u.split("pair=")[1].replace("&interval=", " ") for u in self.net.pedidos if "OHLC" in u]


TODAS = ("var1h", "var30", "var90", "var365")


class Variacoes(Base):
	def test_cada_periodo(self):
		# Agora 100. Ha 1 hora 105, ha 30 dias 125, ha 90 dias 160, ha 1 ano 200.
		self.passos("XBTUSD", (None, "200"), (100, "160"), (60, "125"), (20, "110"), (2 / 24, "105"), (0.5 / 24, "100"))
		s = self.abrir(mostrar=TODAS)
		valores = {c: round(float(s.periodos.valor(BTC, c)), 4) for c in TODAS}
		self.assertEqual(valores, {"var1h": -4.7619, "var30": -20.0, "var90": -37.5, "var365": -50.0})
		self.assertEqual(sorted(self.intervalos()), ["XBTUSD 1", "XBTUSD 1440", "XBTUSD 240", "XBTUSD 60"])
		c = self.campos(linhas.linha_de(s, BTC))
		self.assertEqual((c["var1h"], c["var365"]), ("caiu 4,8%", "caiu 50,0%"))

	def test_a_vela_cobre_o_comeco_do_periodo(self):
		for agora in (AGORA, MEIA_NOITE + 1, MEIA_NOITE + DIA - 1):
			for codigo, (segundos, minutos) in srv.per.VARIACOES.items():
				primeira = (agora // (minutos * 60) - 719) * minutos * 60
				self.assertLessEqual(primeira, agora - segundos, codigo)
		# E as de 1 hora nao cobririam 30 dias: por isso eles usam as de 4 horas.
		self.assertGreater((AGORA // HORA - 719) * HORA, AGORA - 30 * DIA)

	def test_convertida_com_o_cambio_de_cada_data(self):
		# OKB: 50 dolares sempre. O euro valia 1,00 dolar e agora vale 1,25: 50 euros viraram 40.
		self.passos("OKBUSD", (None, "50"))
		self.passos("EURUSD", (None, "1.00"), (10, "1.25"))
		s = self.abrir("EUR", [OKB], TODAS)
		for codigo, certo in (("var1h", 0), ("var30", -20), ("var90", -20), ("var365", -20)):
			self.assertAlmostEqual(float(s.periodos.valor(OKB, codigo)), certo, 6, codigo)

	def test_em_reais_com_a_frankfurter_de_cada_data(self):
		# 100 dolares sempre; o dolar valia 5,00 reais e agora vale 5,80: subiu 16% em reais.
		self.passos("XBTUSD", (None, "100"))
		s = self.abrir("BRL", mostrar=TODAS)
		for codigo in ("var30", "var90", "var365"):
			self.assertAlmostEqual(float(s.periodos.valor(BTC, codigo)), 16, 6, codigo)

	def test_dados_insuficientes(self):
		for idade, certos in ((0.02, ()), (2, ("var1h",)), (29, ("var1h",)), (31, ("var1h", "var30")),
				(89, ("var1h", "var30")), (91, ("var1h", "var30", "var90")), (364, ("var1h", "var30", "var90")), (366, TODAS)):
			self.passos("XBTUSD", (idade, "90"), (idade / 2, "100"))
			s = self.abrir(mostrar=TODAS)
			achados = tuple(c for c in TODAS if not isinstance(s.periodos.valor(BTC, c), str))
			self.assertEqual(achados, certos, idade)
			for c in set(TODAS) - set(certos):
				self.assertEqual(s.periodos.valor(BTC, c), srv.INDISPONIVEL)

	def test_sem_kraken_fica_nao_disponivel_e_nao_pede_nada(self):
		lit = cripto("lighter", "LIT", "Lighter")
		s = self.abrir("EUR", [lit], TODAS + ("media50",))
		c = self.campos(linhas.linha_de(s, lit))
		self.assertEqual({c[k] for k in TODAS + ("media50",)}, {"não disponível"})
		self.assertFalse([u for u in self.net.pedidos if "OHLC" in u or "market_chart" in u or "sparkline" in u])

	def test_calculando_enquanto_carrega(self):
		self.net.cair = {"interval=240": "tempo"}
		s = self.abrir(mostrar=("var30",))
		self.assertEqual(s.periodos.valor(BTC, "var30"), srv.CALCULANDO)
		self.assertIsNone(s.erro_de("kraken"))  # uma vela que falhou nao e a Kraken fora do ar
		self.assertEqual(self.avisos, [])


class Medias(Base):
	def dias(self, pedido, fechamentos, hoje):
		"""Um preco por dia UTC, do mais antigo ao de ontem, e o de hoje."""
		n = len(fechamentos)
		self.net.passos[pedido] = [(MEIA_NOITE - (n - i) * DIA, str(f)) for i, f in enumerate(fechamentos)] + [(MEIA_NOITE, str(hoje))]

	def test_medias_sem_o_dia_de_hoje(self):
		# Ontem fechou a 101, anteontem a 102... ha 200 dias, a 300.
		self.dias("XBTUSD", range(300, 100, -1), 221)
		s = self.abrir(mostrar=("media20", "media50", "media200"))
		# (101 + 120) / 2 = 110,5; (101 + 150) / 2 = 125,5; (101 + 300) / 2 = 200,5
		for codigo, media, acima in (("media20", "110.5", 100), ("media50", "125.5", 76.0956), ("media200", "200.5", 10.2244)):
			m, distancia = s.periodos.valor(BTC, codigo)
			self.assertEqual(m, D(media))
			self.assertAlmostEqual(float(distancia), acima, 3)
		c = self.campos(linhas.linha_de(s, BTC))
		self.assertEqual(c["media20"], "110,50 dólares, preço 100,0% acima")

	def test_exemplo_do_pedido(self):
		self.dias("XBTUSD", [44200] * 60, 45526)
		s = self.abrir(mostrar=("media50",))
		l = linhas.linha_de(s, BTC)
		self.assertEqual(self.campos(l)["media50"], "44.200 dólares, preço 3,0% acima")
		self.assertTrue(l.falar_agora("media50").startswith("Bitcoin, média de 50 dias: 44.200 dólares, preço 3,0% acima. Kraken"))
		self.dias("XBTUSD", [44200] * 60, 44200)
		s = self.abrir(mostrar=("media50",))
		self.assertEqual(self.campos(linhas.linha_de(s, BTC))["media50"], "44.200 dólares, preço igual à média")

	def test_dias_de_menos(self):
		for n, certo in ((19, False), (20, True)):
			self.dias("XBTUSD", [100] * n, 100)
			s = self.abrir(mostrar=("media20",))
			self.assertEqual(not isinstance(s.periodos.valor(BTC, "media20"), str), certo, n)
		self.assertEqual(s.periodos.valor(BTC, "media50"), srv.INDISPONIVEL)

	def test_um_dia_faltando_no_meio(self):
		velas = [(int(MEIA_NOITE) - n * DIA,) + (D(1),) * 5 for n in range(20, -1, -1)]
		self.assertEqual(len(calc.dias_encerrados(velas, 20, AGORA)), 20)
		self.assertIsNone(calc.dias_encerrados(velas[:5] + velas[6:], 20, AGORA))

	def test_convertida(self):
		# Fechos de 100 dolares; o euro fechou a 1,00 em 10 dias e a 1,25 em 10: media de 100 e 80.
		self.dias("OKBUSD", [100] * 20, 100)
		self.dias("EURUSD", ["1.00"] * 10 + ["1.25"] * 10, "1.25")
		s = self.abrir("EUR", [OKB], ("media20",))
		m, distancia = s.periodos.valor(OKB, "media20")
		self.assertEqual(m, D(90))
		self.assertAlmostEqual(float(distancia), (80 / 90 - 1) * 100, 6)

	def test_um_pedido_por_dia(self):
		self.dias("XBTUSD", [100] * 60, 100)
		s = self.abrir(mostrar=("media50",))
		n = self.intervalos().count("XBTUSD 1440")
		self.assertEqual(n, 1)
		for _i in range(9 * 60):  # ate quase meia-noite UTC
			self.hora[0] += 60
			s.tique()
		self.assertEqual(self.intervalos().count("XBTUSD 1440"), 1)
		for _i in range(60):
			self.hora[0] += 60
			s.tique()
		self.assertEqual(self.intervalos().count("XBTUSD 1440"), 2)


class Historicos(Base):
	def pedir(self, s, item, periodo):
		saida = []
		s.historico(item, periodo, lambda r, e, f: saida.append((r, e)))
		self.assertIsNone(saida[0][1])
		return saida[0][0]

	def test_agrupar_por_semana(self):
		d = dt.date
		dias = [(d(2026, 12, 12), D(10), D(15), D(9), D(12), D(1)), (d(2026, 12, 13), D(12), D(13), D(8), D(11), D(2)),
			(d(2026, 12, 14), D(11), D(20), D(10), D(18), D(3)), (d(2026, 12, 17), D(18), D(19), D(17), D(19), D(4))]
		nova, velha = calc.agrupar(dias, calc.segunda_feira, d(2026, 12, 17), "semana")
		self.assertEqual([nova[k] for k in ("dia", "fim", "abertura", "maxima", "dia_max", "minima", "dia_min", "fechamento", "volume",
			"hoje", "inteiro")], [d(2026, 12, 14), d(2026, 12, 17), 11, 20, d(2026, 12, 14), 10, d(2026, 12, 14), 19, 7, True, True])
		self.assertEqual([velha[k] for k in ("dia", "fim", "abertura", "maxima", "dia_max", "minima", "dia_min", "fechamento", "volume",
			"hoje", "inteiro")], [d(2026, 12, 12), d(2026, 12, 13), 10, 15, d(2026, 12, 12), 8, d(2026, 12, 13), 11, 3, False, False])

	def test_agrupar_por_mes(self):
		d = dt.date
		dias = [(d(2026, 11, 30), D(1), D(2), D(1), D(2), None), (d(2026, 12, 1), D(2), D(5), D(2), D(4), D(1))]
		dez, nov = calc.agrupar(dias, calc.primeiro_do_mes, d(2026, 12, 17), "mes")
		self.assertEqual((dez["dia"], dez["inteiro"], nov["inteiro"], nov["volume"]), (d(2026, 12, 1), True, False, None))

	def test_agrupar_por_trimestre(self):
		d = dt.date
		dias = [(d(2026, 9, 29), D(1), D(2), D(1), D(2), None), (d(2026, 10, 1), D(2), D(5), D(2), D(4), D(1))]
		q4, q3 = calc.agrupar(dias, calc.primeiro_do_trimestre, d(2026, 12, 17), "trimestre")
		self.assertEqual((q4["dia"], q4["inteiro"], q3["inteiro"], q3["volume"]), (d(2026, 10, 1), True, False, None))

	def test_agrupar_por_ano(self):
		d = dt.date
		dias = [(d(2025, 12, 30), D(1), D(2), D(1), D(2), None), (d(2026, 1, 1), D(2), D(5), D(2), D(4), D(1))]
		ano26, ano25 = calc.agrupar(dias, calc.primeiro_do_ano, d(2026, 12, 17), "ano")
		self.assertEqual((ano26["dia"], ano26["inteiro"], ano25["inteiro"], ano25["volume"]), (d(2026, 1, 1), True, False, None))

	def test_pior_queda(self):
		# Preco: 100 (oldest), sobe para 300 e flutua ali, cai para 50, sobe para 200 (newest).
		dias = [{"maxima": D(200), "minima": D(50)}, {"maxima": D(300), "minima": D(50)},
			{"maxima": D(300), "minima": D(300)}, {"maxima": D(100), "minima": D(100)}]
		self.assertAlmostEqual(float(calc.pior_queda(dias)), -250 / 3, places=4)
		# So sobe, sem nenhuma vela com minima abaixo da maxima: nunca ha queda.
		sobe = [{"maxima": D(150), "minima": D(150)}, {"maxima": D(100), "minima": D(100)}]
		self.assertEqual(calc.pior_queda(sobe), 0)
		self.assertIsNone(calc.pior_queda([]))

	def test_resultado_de_compra(self):
		# 1000, com 10% de taxa na compra e na venda: 900 / 100 = 9 moedas; 9 * 200 * 0,9 = 1620.
		self.assertEqual(calc.resultado_de_compra(D(1000), D(100), D(200), D("0.1")), D(1620))
		self.assertEqual(calc.resultado_de_compra(D(1000), D(100), D(100), D(0)), D(1000))

	def test_resultado_de_compras_mensais(self):
		# Duas compras de 90, com 10% de taxa: 81 em cada uma; 81/9 + 81/18 = 9 + 4,5 = 13,5 moedas.
		dias = [{"abertura": D(9)}, {"abertura": D(18)}]
		investido, preco_medio, resultado = calc.resultado_de_compras_mensais(D(90), dias, D(20), D("0.1"))
		self.assertEqual(investido, D(180))
		self.assertAlmostEqual(float(preco_medio), 180 / 13.5, places=6)
		# Vendendo as 13,5 moedas a 20, com mais 10% de taxa: 13,5 * 20 * 0,9 = 243.
		self.assertEqual(resultado, D("243.0"))
		self.assertIsNone(calc.resultado_de_compras_mensais(D(90), [], D(20), D(0))[1])

	def test_90_dias_por_semana_e_1_ano_por_mes(self):
		# 100 ha mais de 40 dias, 300 durante um dia, 200 desde entao.
		alto = MEIA_NOITE - 40 * DIA  # 7 de novembro
		self.net.passos["XBTUSD"] = [(0, "100"), (alto, "300"), (alto + DIA, "200")]
		s = self.abrir()
		h = self.pedir(s, BTC, 90)
		# De 19 de setembro, um sabado, a 17 de dezembro: 2 dias, 12 semanas inteiras e a atual.
		self.assertEqual((len(h["dias"]), float(h["var"])), (14, 100.0))
		nomes = [linhas.LinhaDia(d, "USD", h).nome for d in h["dias"]]
		self.assertEqual((nomes[0], nomes[1], nomes[-1]), ("esta semana, 14 de dezembro a 17 de dezembro",
			"7 de dezembro a 13 de dezembro", "19 de setembro a 20 de setembro"))
		texto = linhas.resumo_do_historico("Bitcoin", h, "USD")
		self.assertTrue(texto.startswith("Resumo: em 90 dias, Bitcoin subiu 100,0%. O maior preço deste histórico foi 300,00 dólares, "
			"sábado, 7 de novembro. O menor foi 100,00 dólares, "), texto)
		h = self.pedir(s, BTC, 365)
		self.assertEqual(len(h["dias"]), 13)
		nomes = [linhas.LinhaDia(d, "USD", h).nome for d in h["dias"]]
		self.assertEqual((nomes[0], nomes[1]), ("dezembro de 2026, até agora", "novembro de 2026"))
		self.assertTrue(nomes[-1].startswith("dezembro de 2025, a partir de 18 de dezembro"), nomes[-1])
		nov = {c: v for c, _r, v in linhas.LinhaDia(h["dias"][1], "USD", h).campos()}
		self.assertEqual((nov["curta"], nov["maxima"]), ("fechou em 200,00 dólares, subiu 100,0% no mês",
			"300,00 dólares, sábado, 7 de novembro"))

	def test_30_dias_um_por_linha(self):
		self.passos("XBTUSD", (None, "80"), (10, "100"))
		s = self.abrir()
		h = self.pedir(s, BTC, 30)
		self.assertIn(len(h["dias"]), (29, 30))
		self.assertEqual(float(h["var"]), 25.0)
		self.assertEqual(len(self.pedir(s, BTC, 7)["dias"]), 7)

	def test_convertido(self):
		self.passos("OKBUSD", (None, "50"))
		self.passos("EURUSD", (None, "1.00"), (10, "1.25"))
		s = self.abrir("EUR", [OKB])
		h = self.pedir(s, OKB, 90)
		self.assertEqual((h["dias"][0]["fechamento"], h["dias"][-1]["abertura"], float(h["var"])), (D(40), D(50), -20.0))
		self.assertTrue(h["convertido"])

	def test_moeda_comum_e_sem_kraken(self):
		s = self.abrir("EUR")
		usd = {"tipo": "moeda", "id": "BRL"}
		for periodo, tipo in ((30, "dia"), (90, "semana"), (365, "mes")):
			h = self.pedir(s, usd, periodo)
			self.assertEqual(h["dias"][0].get("tipo", "dia"), tipo)
			# O euro comprava 5,00 / 0,9378 reais; agora, 5,80 / 0,9378: o real caiu 13,8%.
			self.assertAlmostEqual(float(h["var"]), (5.0 / 5.8 - 1) * 100, 6)
			linhas.resumo_do_historico("Real", h, "EUR")
			[linhas.LinhaDia(d, "EUR", h).campos() for d in h["dias"]]
		h = self.pedir(s, cripto("lighter", "LIT", "Lighter"), 90)
		self.assertIn("só há histórico de 7 dias", linhas.resumo_do_historico("Lighter", h, "EUR"))

	def test_2_anos_por_mes(self):
		# 100 ate 719 dias atras (fora da janela de 2 anos); 300 desde entao.
		self.passos("XBTUSD", (None, "100"), (719, "300"))
		s = self.abrir()
		h = self.pedir(s, BTC, srv.per.DOIS_ANOS)
		self.assertEqual(h["dias"][0]["tipo"], "mes")
		self.assertTrue(h["dias"][0]["hoje"])
		self.assertGreater(len(h["dias"]), 20)
		self.assertEqual(float(h["var"]), 0.0)  # 300 o tempo todo dentro da janela pedida

	def test_5_anos_por_trimestre(self):
		# 500 ate 1800 dias atras (dentro da janela de 5 anos); 1000 desde entao.
		self.passos("XBTUSD", (None, "500"), (1800, "1000"))
		s = self.abrir()
		h = self.pedir(s, BTC, 1825)
		self.assertEqual(h["dias"][0]["tipo"], "trimestre")
		self.assertGreater(len(h["dias"]), 10)
		self.assertEqual(float(h["var"]), 100.0)  # ha 1825 dias ainda valia 500

	def test_tudo_por_ano(self):
		self.passos("XBTUSD", (None, "100"))
		s = self.abrir()
		h = self.pedir(s, BTC, srv.per.TUDO)
		self.assertEqual(h["dias"][0]["tipo"], "ano")
		self.assertTrue(h["dias"][0]["hoje"])
		self.assertGreater(len(h["dias"]), 5)
		self.assertEqual(float(h["var"]), 0.0)

	def test_periodos_longos_so_com_a_kraken(self):
		s = self.abrir("BRL")
		for periodo in (srv.per.DOIS_ANOS, 1825, srv.per.TUDO):
			h = self.pedir(s, BTC, periodo)
			self.assertEqual(h["dias"], [])
			self.assertIn("não há histórico disponível", linhas.resumo_do_historico("Bitcoin", h, "BRL").lower())
			h = self.pedir(s, {"tipo": "moeda", "id": "USD"}, periodo)
			self.assertEqual(h["dias"], [])
		s = self.abrir("USD")
		h = self.pedir(s, cripto("lighter", "LIT", "Lighter"), srv.per.TUDO)
		self.assertEqual(h["dias"], [])
		self.assertIn("não tem Lighter", linhas.resumo_do_historico("Lighter", h, "USD"))


class Simulacao(Base):
	def simular(self, s, item, periodo, investido, taxa):
		saida = []
		s.simular(item, periodo, investido, taxa, lambda r, m: saida.append((r, m)))
		return saida[0]

	def test_resultado_com_taxa(self):
		# Comprou ha 7 dias por 100; agora vale 200. 10% de taxa na compra e na venda.
		self.passos("XBTUSD", (7, "100"), (0, "200"))
		s = self.abrir()
		r, motivo = self.simular(s, BTC, 7, D(1000), D("0.1"))
		self.assertIsNone(motivo)
		self.assertEqual(r["investido"], D(1000))
		self.assertEqual(r["preco_compra"], D(100))
		self.assertEqual(r["preco_venda"], D(200))
		# 1000 * 0,9 / 100 = 9 moedas; 9 * 200 * 0,9 = 1620
		self.assertEqual(r["resultado"], D(1620))
		# O dia do pulo tem minima 100 e maxima 200: o calculo, por grupo, assume o pior caso.
		self.assertEqual(r["pior_queda"], D(-50))
		texto = linhas.texto_da_simulacao(r)
		self.assertIn("620,00 dólares a mais do que você investiu, subiu 62,0%", texto)
		self.assertIn("maior queda no caminho foi de 50,0%", texto)

	def test_linha_simulacao_campos(self):
		self.passos("XBTUSD", (7, "100"), (0, "200"))
		s = self.abrir()
		r, _motivo = self.simular(s, BTC, 7, D(1000), D("0.1"))
		linha = linhas.LinhaSimulacao(r)
		self.assertEqual(linha.nome, "Bitcoin")
		campos = {c: v for c, _r, v in linha.campos()}
		self.assertEqual(campos["curta"], linhas.texto_da_simulacao(r))
		self.assertEqual(campos["investido"], "1.000,00 dólares")
		self.assertEqual(campos["preco_compra"], "100,00 dólares")
		self.assertEqual(campos["preco_venda"], "200,00 dólares")
		self.assertEqual(campos["resultado"], "1.620,00 dólares")
		self.assertIn("620,00 dólares a mais do que você investiu", campos["ganho"])
		self.assertIn("50,0%", campos["pior_queda"])

	def test_texto_da_simulacao_sem_queda_e_com_perda(self):
		sem_queda = linhas.texto_da_simulacao({"nome": "Bitcoin", "moeda": "USD", "data_compra": dt.date(2026, 1, 1),
			"investido": D(100), "resultado": D(100), "pior_queda": D(0)})
		self.assertIn("nunca caiu abaixo", sem_queda)
		com_perda = linhas.texto_da_simulacao({"nome": "Bitcoin", "moeda": "USD", "data_compra": dt.date(2026, 1, 1),
			"investido": D(100), "resultado": D(80), "pior_queda": D(-30)})
		self.assertIn("20,00 dólares a menos do que você investiu, caiu 20,0%", com_perda)

	def test_sem_par_na_kraken_recusa(self):
		s = self.abrir()
		r, motivo = self.simular(s, cripto("lighter", "LIT", "Lighter"), 7, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Lighter", motivo)

	def test_moeda_comum_nao_simula(self):
		s = self.abrir()
		r, motivo = self.simular(s, {"tipo": "moeda", "id": "USD"}, 7, D(100), D(0))
		self.assertIsNone(r)

	def test_periodo_longo_em_reais_nao_simula(self):
		s = self.abrir("BRL")
		r, motivo = self.simular(s, BTC, srv.per.TUDO, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Bitcoin", motivo)

	def simular_mensal(self, s, item, periodo, mensal, taxa):
		saida = []
		s.simular_mensal(item, periodo, mensal, taxa, lambda r, m: saida.append((r, m)))
		return saida[0]

	def test_mensal_com_preco_constante(self):
		# Preco parado em 100 o tempo todo: toda compra sai pelo mesmo preco.
		# 1 ano comeca no meio de um mes (17 de dezembro de 2026 menos 364 dias): o mes cortado
		# no inicio nao vira compra, so os 12 meses inteiros ate hoje.
		self.passos("XBTUSD", (None, "100"))
		s = self.abrir()
		r, motivo = self.simular_mensal(s, BTC, 365, D(100), D(0))
		self.assertIsNone(motivo)
		self.assertEqual(r["compras"], 12)
		self.assertEqual(r["investido"], D(1200))
		self.assertEqual(r["preco_medio"], D(100))
		self.assertEqual(r["preco_venda"], D(100))
		self.assertEqual(r["resultado"], r["investido"])
		self.assertEqual(r["pior_queda"], 0)
		texto = linhas.texto_da_simulacao_mensal(r)
		self.assertIn("preço médio pago foi de 100,00 dólares", texto)
		self.assertIn("nunca caiu abaixo", texto)

	def test_linha_simulacao_mensal_campos(self):
		self.passos("XBTUSD", (None, "100"))
		s = self.abrir()
		r, _motivo = self.simular_mensal(s, BTC, 365, D(100), D(0))
		linha = linhas.LinhaSimulacaoMensal(r)
		self.assertEqual(linha.nome, "Bitcoin")
		campos = {c: v for c, _r, v in linha.campos()}
		self.assertEqual(campos["curta"], linhas.texto_da_simulacao_mensal(r))
		self.assertEqual(campos["mensal"], "100,00 dólares")
		self.assertEqual(campos["compras"], "12")
		self.assertEqual(campos["investido"], "1.200,00 dólares")
		self.assertEqual(campos["preco_medio"], "100,00 dólares")
		self.assertEqual(campos["preco_venda"], "100,00 dólares")
		self.assertEqual(campos["resultado"], "1.200,00 dólares")
		self.assertIn("nunca caiu abaixo", campos["pior_queda"])

	def test_mensal_moeda_mais_nova_que_o_periodo_conta_o_mes_cortado(self):
		# A moeda so existe ha 100 dias: o primeiro mes, incompleto, e o unico comeco possivel,
		# e por isso conta como compra (ao contrario de um periodo que corta uma moeda mais velha).
		self.passos("XBTUSD", (100, "100"))
		s = self.abrir()
		r, motivo = self.simular_mensal(s, BTC, 365, D(100), D(0))
		self.assertIsNone(motivo)
		self.assertEqual(r["compras"], 4)  # o mes cortado ha 100 dias, mais 3 meses inteiros

	def test_mensal_sem_par_na_kraken_recusa(self):
		s = self.abrir()
		r, motivo = self.simular_mensal(s, cripto("lighter", "LIT", "Lighter"), 365, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Lighter", motivo)

	def test_mensal_periodo_longo_em_reais_nao_simula(self):
		s = self.abrir("BRL")
		r, motivo = self.simular_mensal(s, BTC, srv.per.TUDO, D(100), D(0))
		self.assertIsNone(r)
		self.assertIn("Bitcoin", motivo)


class Porcentagem(Base):
	def preparar(self, preco="45500"):
		self.net.passos["XBTUSD"] = [(0, preco)]
		s = self.servico("USD")
		m = s.alertas.modelo(BTC)
		s.alertas.em_edicao = (m["kraken"], "USD")
		s.preparar_alertas(lambda e: None)
		s.alertas.em_edicao = None
		return s, m

	def test_exemplo_do_pedido(self):
		s, m = self.preparar()
		self.assertEqual(s.alertas.criar(m, ale.DESCE, D(5), False, True), "")
		a = s.alertas.lista[0]
		self.assertEqual((a["alvo"], a["partida"], a["porcento"]), (D(43225), D(45500), D(5)))
		self.assertEqual(linhas.texto_inicial(linhas.LinhaAlerta(s, a)),
			"Bitcoin, cair 5% desde 45.500 dólares, alvo 43.225 dólares, ativo")
		self.preco("XBTUSD", "43200")
		self.andar(s, 35)
		self.assertEqual(self.avisos, ["Alerta: Bitcoin caiu a 43.200 dólares. Seu alvo era 43.225 dólares, "
			"cair 5% desde 45.500 dólares."])
		self.assertIn("alvo 43.225 dólares, disparou", linhas.texto_inicial(linhas.LinhaDisparo(s, s.alertas.disparos[0])))

	def test_subir_e_casas(self):
		s, m = self.preparar()
		self.assertEqual(s.alertas.criar(m, ale.SOBE, D("2.5"), False, True), "")
		self.assertEqual(s.alertas.lista[0]["alvo"], D("46637.5"))
		self.assertIn("subir 2,5% desde", ale.condicao_txt(s.alertas.lista[0]))
		self.assertEqual(ale.alvo_por_porcento(ale.DESCE, D(10), D("0.0000123456")), D("0.0000111110"))
		self.assertEqual(s.alertas.criar(m, ale.SOBE, D(150), False, True), "")  # subir mais de 100% pode
		self.assertEqual(s.alertas.lista[1]["alvo"], D(113750))

	def test_a_partida_falada_fecha_a_conta(self):
		# Caso real da 0.3.0: dizia "desde 45.823", mas a conta partia de 45.822,50.
		s, m = self.preparar("45822.50")
		self.assertEqual(s.alertas.criar(m, ale.SOBE, D("0.5"), False, True), "")
		a = s.alertas.lista[0]
		frase = "subir 0,5% desde 45.822,50 dólares, alvo 46.051,61 dólares"
		self.assertEqual(ale.condicao_txt(a), frase)
		campos = {c: v for c, _r, v in linhas.LinhaAlerta(s, a).campos()}
		self.assertEqual(campos["partida"], "45.822,50 dólares")
		for partida, texto in (("45500", "45.500 dólares"), ("2.34561", "2,34561 dólares"), ("0.123456", "0,123456 dólar"),
				("8.98", "8,98 dólares"), ("0.0000123456", "0,0000123456 dólar"), ("123.4567891234", "123,457 dólares")):
			self.assertEqual(ale.partida_txt({"partida": D(partida), "moeda": "USD"}), texto)

	def test_recusas(self):
		s, m = self.preparar()
		for valor in (None, D(0), D(-5)):
			self.assertIn("maior que zero", s.alertas.criar(m, ale.SOBE, valor, False, True))
		for valor in (D(100), D(250)):
			self.assertIn("100% ou mais", s.alertas.criar(m, ale.DESCE, valor, False, True))
		self.assertEqual(s.alertas.lista, [])

	def test_repete_com_o_mesmo_alvo_e_editar_mantem_a_partida(self):
		s, m = self.preparar()
		s.alertas.criar(m, ale.DESCE, D(5), True, True)
		a = s.alertas.lista[0]
		for valor, avisos in (("43000", 1), ("43300", 1), ("43500", 1), ("43225", 2)):  # rearma em 43.441,13
			self.preco("XBTUSD", valor)
			self.andar(s, 35)
			self.assertEqual((len(self.avisos), a["alvo"]), (avisos, D(43225)), valor)
		self.assertEqual(s.alertas.editar(a, ale.DESCE, D(10), True, True), "")
		self.assertEqual((a["partida"], a["alvo"]), (D(45500), D(40950)))
		self.assertEqual(s.alertas.editar(a, ale.DESCE, D(40000), True), "")
		self.assertEqual((a["partida"], a["porcento"], a["alvo"]), (None, None, D(40000)))

	def test_sobrevive_ao_reinicio_e_a_pausa(self):
		s, m = self.preparar()
		s.alertas.criar(m, ale.DESCE, D(5), False, True)
		s = self.reiniciar(s)
		self.assertEqual(s.alertas.lista[0]["partida"], D(45500))
		self.preco("XBTUSD", "43000", AGORA + HORA)
		self.preco("XBTUSD", "45000", AGORA + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 10)
		self.assertIn("Enquanto os alertas estavam parados, Bitcoin caiu a 43.000", self.avisos[0])


class Comparar(Base):
	def linhas(self, s, a, b):
		s.periodos.comparando = [a, b]
		for _i in range(12):
			s.tique()
			self.hora[0] += 1
		return {c: linhas.texto_inicial(linhas.LinhaComparacao(s, [a, b], c)) for c in linhas.LinhaComparacao.CODIGOS}

	def test_lado_a_lado(self):
		self.passos("XBTUSD", (None, "100"), (10, "108"))
		self.passos("ETHUSD", (None, "50"), (10, "49"))
		s = self.abrir(favoritos=[BTC, ETH])
		l = self.linhas(s, BTC, ETH)
		self.assertEqual(l["var30"], "em 30 dias: Bitcoin subiu 8,0%, Ethereum caiu 2,0%")
		self.assertEqual(l["preco"], "preço: Bitcoin 108,00 dólares, Ethereum 49,00 dólares")
		self.assertEqual(l["razao"], "quanto uma vale na outra: 1 Bitcoin vale 2,20408 Ethereum")  # 108 / 49
		self.assertEqual(l["razao_inversa"], "ao contrário: 1 Ethereum vale 0,453704 Bitcoin")  # 49 / 108
		self.assertIn("Bitcoin 1", l["posicao"])
		self.assertFalse([t for t in l.values() if "calculando" in t], l)
		# As velas vieram mesmo com tudo escondido nas listas.
		self.assertEqual(s.periodos.visiveis(), [])

	def test_um_lado_faltando(self):
		s = self.abrir("EUR")
		l = self.linhas(s, BTC, cripto("lighter", "LIT", "Lighter"))
		self.assertTrue(l["var30"].endswith("Lighter não disponível"), l["var30"])
		self.assertIn("Bitcoin caiu", l["var30"])
		self.assertIn("Kraken", l["fonte"])
		self.assertIn("CoinGecko", l["fonte"])
		del s.mercado["lighter"]
		self.assertEqual(linhas.texto_inicial(linhas.LinhaComparacao(s, [BTC, cripto("lighter", "LIT", "Lighter")], "razao")),
			"quanto uma vale na outra: não disponível, falta o preço de Lighter")


class Informacoes(Base):
	def test_padrao_e_a_tela_de_sempre(self):
		s = self.abrir("EUR")
		self.assertEqual([c for c, _r, _v in linhas.linha_de(s, BTC).campos()],
			["curta", "var7", "max24", "min24", "volume", "valor_mercado", "posicao", "fonte"])
		self.assertEqual({i.split()[1] for i in self.intervalos()}, {"60"})  # nada de novo e pedido

	def test_arquivo_da_02(self):
		caminho = os.path.join(self.pasta.name, "dados.json")
		comum = {"id": "a1", "item": {"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"}, "moeda": "USD",
			"sentido": "sobe", "alvo": "46000", "criado": 1.0, "kraken": {"USD": {"codigo": "XXBTZUSD", "pedido": "XBTUSD"}}}
		antigo = {"moeda": "USD", "intervalo": 45, "chave": "abc", "falar_foco": True, "minima": "1", "som": True,
			"favoritos": [comum["item"]], "alertas": [dict(comum, repetir=True, pausado=False, armado=False, verificado=2.0)],
			"disparos": [dict(comum, id="d1", alerta="a1", valor="46010", quando=3.0, precisao=0, pausa=False, aproximado=False)],
			"precos": {"bitcoin": {"valor": "45700", "moeda": "USD", "momento": 1.0}}, "taxas": {"EUR": ["0.93", "2026-12-16"]}}
		with open(caminho, "w", encoding="utf-8") as f:
			json.dump(antigo, f)
		d = dados.Dados(caminho)
		self.assertEqual((len(d.favoritos), len(d.alertas), len(d.disparos), d.som, d.informacoes), (1, 1, 1, True, inf.padrao()))
		self.assertEqual((d.alertas[0]["porcento"], d.alertas[0]["alvo"], d.alertas[0]["armado"]), (None, D(46000), False))
		self.assertEqual(ale.condicao_txt(d.alertas[0]), "subir até 46.000 dólares")
		d.gravar()
		with open(caminho, encoding="utf-8") as f:
			novo = json.load(f)
		for k in antigo:
			if k not in ("alertas", "disparos"):
				self.assertEqual(novo[k], antigo[k], k)
		self.assertEqual({k: novo["alertas"][0][k] for k in antigo["alertas"][0]}, antigo["alertas"][0])

	def test_normalizar(self):
		self.assertEqual(inf.normalizar(None), inf.padrao())
		self.assertEqual(inf.normalizar([["x", True], 3, ["var7"]]), inf.padrao())
		r = inf.normalizar([["fonte", False], ["media50", True], ["curta", False], ["media50", False]])
		self.assertEqual(r[0], ["curta", True])
		self.assertEqual(sorted(c for c, _v in r), sorted(inf.CODIGOS))
		self.assertIn(["fonte", True], r)
		self.assertIn(["media50", True], r)

	def test_ordem_escolhida(self):
		s = self.abrir("EUR")
		s.preferencias("EUR", 30, "", informacoes=inf.normalizar([["curta", True], ["fonte", True], ["media50", True]]))
		codigos = [c for c, _r, _v in linhas.linha_de(s, BTC).campos()]
		self.assertEqual(codigos[0], "curta")
		self.assertLess(codigos.index("fonte"), codigos.index("media50"))
		self.assertEqual(dados.Dados(s.dados.caminho).informacoes, s.dados.informacoes)

	def test_so_pede_o_que_aparece_comecando_pelo_foco(self):
		s = self.servico("EUR", [BTC, ETH])
		next(i for i in s.dados.informacoes if i[0] == "media50")[1] = True
		s.aba, s.ao_mudar = "favoritos", s.mudou_tela
		s.vizinhanca = lambda: [ETH, BTC]  # o foco esta no Ethereum
		s.tique()
		longas = [i for i in self.intervalos() if not i.endswith(" 60")]
		self.assertEqual(longas, ["ETHEUR 1440", "XBTEUR 1440"])


class SemAtraso(Base):
	"""Tempo simulado com duracao de rede: as filas, o ritmo de 1 por segundo e 75 moedas."""

	def simular(self, duracao_da_vela, segundos=240, cair=None):
		tabela = moedas.carregar_tabela()
		self.net.moedas = [(i, i, i.title(), 10, 1.0, n + 1) for n, i in enumerate(tabela)]
		for k in tabela.values():
			for par in k.values():
				self.net.kraken.setdefault(par["pedido"], (par["codigo"], "10", "10", "10"))
		s = self.servico("USD")
		for i in s.dados.informacoes:
			i[1] = True
		agora, filas, ultimo, comecos = self.hora, {n: [] for n in s._filas}, [-9], []
		ocupada = {}

		class Fila:
			def __init__(self, nome):
				self.nome = nome

			def pedir(self, prioridade, tarefa, fim):
				filas[self.nome].append((prioridade, len(filas[self.nome]), tarefa, fim))

			def encerrar(self):
				pass
		s._filas = {n: Fila(n) for n in s._filas}

		def passo():
			for nome, fila in filas.items():
				if nome in ocupada:
					fim_em, tarefa, fim = ocupada[nome]
					if agora[0] >= fim_em:
						del ocupada[nome]
						r = erro = None
						try:
							r = tarefa()
						except rede.ErroFonte as e:
							erro = e
						fim(r, erro)
				elif fila and (nome not in ("kraken", "velas") or agora[0] - ultimo[0] >= 1.1):
					fila.sort(key=lambda x: x[:2])
					_p, _n, tarefa, fim = fila.pop(0)
					if nome in ("kraken", "velas"):
						ultimo[0] = agora[0]
						comecos.append(agora[0])
					ocupada[nome] = (agora[0] + (duracao_da_vela if nome == "velas" else 0.3), tarefa, fim)
		s.aba, s.ao_mudar = "criptos", s.mudou_tela
		s.vizinhanca = lambda: [s.item_cripto(i) for i in s.maiores]
		self.net.passos["XBTUSD"] = [(0, "45700")]
		for n in range(int(60 * 10)):
			agora[0] = AGORA + n / 10
			if n % 10 == 0:
				s.tique()
			passo()
		self.assertEqual(s.alertas.criar(s.alertas.modelo(BTC), ale.SOBE, D(46000), False), "")
		self.net.cair = cair or {}
		mudou = agora[0]
		self.net.passos["XBTUSD"].append((mudou, "46010"))
		while not any("46.010" in a for a in self.avisos):
			agora[0] = round(agora[0] + 0.1, 1)
			self.assertLess(agora[0] - mudou, segundos, "o alerta nao saiu")
			if int(agora[0] * 10) % 10 == 0:
				s.tique()
			passo()
		self.assertGreaterEqual(min(b - a for a, b in zip(comecos, comecos[1:])), 1.0)
		faltam = sum(len(s.periodos._faltas(s.item_cripto(i), s.periodos.visiveis())) for i in s.maiores)
		self.assertGreater(faltam, 50)  # as moedas ainda estavam mesmo carregando
		return agora[0] - mudou

	def test_alerta_sai_no_prazo_com_tudo_carregando(self):
		self.assertLessEqual(self.simular(0.5), 35)

	def test_velas_lentas_ou_falhando_nao_seguram_o_alerta(self):
		self.assertLessEqual(self.simular(15), 35)

	def test_velas_fora_do_ar(self):
		self.assertLessEqual(self.simular(15, cair={"OHLC": "tempo"}), 35)
		self.assertFalse([a for a in self.avisos if "conexão" in a])


if __name__ == "__main__":
	unittest.main()
