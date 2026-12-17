# -*- coding: utf-8 -*-
# Alertas com relogio e rede simulados. Rodar na raiz:  py -m unittest discover -s tests -v
import json
import os
import sys
import unittest
from decimal import Decimal as D
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador as sim  # noqa: E402
import test_market  # noqa: E402
from test_market import BTC, ETH, OKB, cripto  # noqa: E402

from marketToolsLib import alertas as ale, dados, linhas, servico as srv  # noqa: E402

MIN, HORA, DIA = 60, 3600, 86400


class Base(test_market.Base):
	def setUp(self):
		super().setUp()
		# Um horario redondo, no meio de uma vela de 1 minuto e de 1 hora.
		self.hora[0] = self.hora[0] // HORA * HORA + 30 * MIN + 20

	def iniciar(self, moeda="USD"):
		"""Servico com o Bitcoin a 45.700 dolares e a janela fechada."""
		self.net.passos["XBTUSD"] = [(0, "45700")]
		return self.servico(moeda)

	def preco(self, pedido, valor, quando=None):
		self.net.passos.setdefault(pedido, [(0, self.net.kraken[pedido][1])]).append(
			(self.hora[0] if quando is None else quando, valor))

	def criar(self, s, alvo, sentido=ale.SOBE, repetir=False, item=BTC):
		modelo = s.alertas.modelo(item)
		s.alertas.em_edicao = (modelo["kraken"], modelo["moeda"])
		s.preparar_alertas(lambda erro: self.assertIsNone(erro))
		s.alertas.em_edicao = None
		motivo = s.alertas.criar(modelo, sentido, D(alvo), repetir)
		self.assertEqual(motivo, "")
		return s.alertas.lista[-1]

	def andar(self, s, segundos, passo=5):
		"""O tempo passa com o NVDA aberto: o temporizador bate a cada 5 segundos."""
		for _i in range(0, segundos, passo):
			self.hora[0] += passo
			(s.tique if s.ao_mudar else s.tique_alertas)()

	def dormir(self, segundos):
		self.hora[0] += segundos

	def reiniciar(self, s):
		s.encerrar()
		d = dados.Dados(s.dados.caminho)
		return srv.Servico(d, lambda f, *a: f(*a), self.avisos.append, lambda: self.hora[0], sim.FilaImediata)


class Disparo(Base):
	def test_subir_dispara_uma_vez(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.andar(s, 120)
		self.assertEqual(self.avisos, [])
		self.preco("XBTUSD", "46010")
		self.andar(s, 35)
		self.assertEqual(self.avisos, ["Alerta: Bitcoin chegou a 46.010 dólares. Seu alvo era 46.000 dólares."])
		self.assertEqual((s.alertas.lista, len(s.alertas.disparos)), ([], 1))
		self.preco("XBTUSD", "45000")
		self.andar(s, 60)
		self.preco("XBTUSD", "47000")
		self.andar(s, 60)
		self.assertEqual(len(self.avisos), 1)

	def test_cair_e_igual_ao_alvo(self):
		s = self.iniciar()
		self.criar(s, "45000", ale.DESCE)
		self.criar(s, "46000")
		self.preco("XBTUSD", "45000")
		self.andar(s, 35)
		self.preco("XBTUSD", "46000")
		self.andar(s, 35)
		self.assertEqual(self.avisos, ["Alerta: Bitcoin caiu a 45.000 dólares. Seu alvo era 45.000 dólares.",
			"Alerta: Bitcoin chegou a 46.000 dólares. Seu alvo era 46.000 dólares."])

	def test_ja_cumprido_e_recusas(self):
		s = self.iniciar()
		self.criar(s, "46000")
		m = s.alertas.modelo(BTC)
		for sentido, alvo in ((ale.SOBE, "45700"), (ale.SOBE, "45000"), (ale.DESCE, "45700"), (ale.DESCE, "50000")):
			self.assertIn("O preço já está em 45.700 dólares", s.alertas.criar(m, sentido, D(alvo), False))
		self.assertIn("alerta igual", s.alertas.criar(m, ale.SOBE, D("46000.00"), False))
		self.assertEqual(len(s.alertas.lista), 1)
		self.assertIn("só preços da Kraken", s.alertas.motivo_de_recusa(cripto("lighter", "LIT", "Lighter")))
		self.assertIn("uma vez por dia", s.alertas.motivo_de_recusa({"tipo": "moeda", "id": "USD", "sigla": "USD", "nome": "D"}))
		self.assertEqual(s.alertas.motivo_de_recusa(BTC), "")
		self.dormir(200)  # preco velho nao serve para criar
		self.assertIn("Ainda não tenho", s.alertas.criar(m, ale.SOBE, D("47000"), False))

	def test_repetir_so_depois_de_se_afastar(self):
		s = self.iniciar()
		a = self.criar(s, "46000", repetir=True)
		for valor, avisos in (("46100", 1), ("45900", 1), ("46200", 1), ("45770", 1), ("45990", 1), ("46001", 2), ("46500", 2)):
			self.preco("XBTUSD", valor)  # 0,5% abaixo de 46.000 e 45.770
			self.andar(s, 35)
			self.assertEqual(len(self.avisos), avisos, valor)
		self.assertEqual((len(s.alertas.disparos), a["armado"]), (2, False))
		self.assertIn("esperando o preço se afastar", s.alertas.estado(a))

	def test_repetir_caindo(self):
		s = self.iniciar()
		self.criar(s, "45000", ale.DESCE, repetir=True)
		for valor, avisos in (("44900", 1), ("45200", 1), ("44800", 1), ("45225", 1), ("45000", 2)):
			self.preco("XBTUSD", valor)
			self.andar(s, 35)
			self.assertEqual(len(self.avisos), avisos, valor)

	def test_varios_juntos_numa_mensagem(self):
		s = self.iniciar()
		s.dados.som, tocou = True, []
		s.tocar = lambda: tocou.append(1)
		self.criar(s, "46000")
		self.criar(s, "45999.5")
		self.criar(s, "1400", item=ETH)
		self.preco("XBTUSD", "46010")
		self.preco("ETHUSD", "1401")
		self.andar(s, 35)
		self.assertEqual(len(self.avisos), 1)
		self.assertTrue(self.avisos[0].startswith("3 alertas: Bitcoin chegou a 46.010 dólares. Seu alvo era 46.000"))
		self.assertIn("Bitcoin chegou a 46.010,00 dólares. Seu alvo era 45.999,50 dólares.", self.avisos[0])
		self.assertIn("Ethereum chegou a 1.401,00 dólares. Seu alvo era 1.400 dólares.", self.avisos[0])
		self.assertEqual(tocou, [1])

	def test_som_desligado_por_padrao(self):
		s = self.iniciar()
		s.tocar = lambda: self.fail("tocou")
		self.criar(s, "46000")
		self.preco("XBTUSD", "46010")
		self.andar(s, 35)
		self.assertEqual(len(self.avisos), 1)

	def test_trocar_a_moeda_padrao_nao_muda_o_alerta(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		s.preferencias("BRL", 30, "")
		self.andar(s, 60)
		self.assertEqual((a["moeda"], a["alvo"]), ("USD", D(46000)))
		self.preco("XBTUSD", "46010")
		self.andar(s, 35)
		self.assertEqual(self.avisos, ["Alerta: Bitcoin chegou a 46.010 dólares. Seu alvo era 46.000 dólares."])

	def test_cem_disparos_no_maximo(self):
		s = self.iniciar()
		a = self.criar(s, "46000", repetir=True)
		for i in range(120):
			s.alertas._registrar(a, D(46000 + i), self.hora[0], 0, False)
		self.assertEqual((len(s.alertas.disparos), s.alertas.disparos[0]["valor"]), (100, D(46119)))


class Consultas(Base):
	def test_janela_fechada_pede_so_os_alertas(self):
		s = self.iniciar("EUR")
		s.dados.favoritos.append(dict(ETH))
		self.criar(s, "60", item=OKB)
		self.criar(s, "41000")
		del self.net.pedidos[:]
		self.andar(s, 300)
		self.assertEqual({u.split("pair=")[1] for u in self.net.pedidos}, {"EURUSD,OKBUSD,XBTEUR"})
		self.assertEqual(len(self.net.pedidos), 10)  # um a cada 30 segundos

	def test_sem_alerta_ligado_nada_e_pedido(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		s.alertas.pausar(a, True)
		del self.net.pedidos[:]
		self.andar(s, 300)
		self.assertEqual(self.net.pedidos, [])

	def test_janela_aberta_usa_a_mesma_consulta(self):
		s = self.iniciar()
		s.dados.favoritos.append(dict(ETH))
		self.criar(s, "46000")
		s.ao_mudar = lambda: None
		self.andar(s, 10, 1)
		del self.net.pedidos[:]
		self.andar(s, 60, 1)
		s.tique_alertas()  # o temporizador de fundo tambem bate, e nao repete nada
		self.assertEqual([u.split("pair=")[1] for u in self.net.pedidos if "Ticker" in u], ["ETHUSD,XBTUSD"] * 2)
		self.preco("XBTUSD", "46010")
		self.andar(s, 35, 1)
		self.assertEqual(len(self.avisos), 1)

	def test_nunca_dispara_com_preco_guardado_ou_da_coingecko(self):
		s = self.iniciar()
		s.dados.favoritos.append(dict(BTC))
		self.criar(s, "46000")
		s.ao_mudar = lambda: None
		self.net.cair = {"kraken": "conexao"}
		self.net.moedas[0] = ("bitcoin", "btc", "Bitcoin", 60000, 1.0, 1)
		s.dados.precos["bitcoin"] = {"valor": D(60000), "moeda": "USD", "momento": self.hora[0]}
		self.andar(s, 900, 1)
		self.assertFalse([a for a in self.avisos if a.startswith("Alerta")])
		self.assertEqual(len(s.alertas.lista), 1)

	def test_resposta_que_atravessou_a_suspensao_nao_conta(self):
		s = self.iniciar()
		self.criar(s, "46000")
		inicio = self.hora[0]
		self.dormir(2 * HORA)
		s.ticker["XXBTZUSD"] = dict(s.ticker["XXBTZUSD"], ultimo=D(50000), consultado=inicio, inicio=inicio)
		s.alertas.novos_precos(["XBTUSD"], {"XXBTZUSD": 1}, inicio)
		self.assertEqual(self.avisos, [])

	def test_queda_de_rede_avisa_uma_vez(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.andar(s, 60)
		self.net.cair = {"kraken": "conexao"}
		self.andar(s, 40)  # uma falha isolada
		self.assertEqual(self.avisos, [])
		self.andar(s, 1800)
		self.assertEqual(len(self.avisos), 1)
		self.assertTrue(self.avisos[0].startswith("Os alertas estão sem conexão."), self.avisos)
		self.net.cair = {}
		self.andar(s, 180)
		self.assertEqual(self.avisos[1:], ["A conexão voltou. Os alertas estão funcionando de novo."])

	def test_par_que_sumiu_avisa_uma_vez(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.criar(s, "47000")
		del self.net.kraken["XBTUSD"]
		self.andar(s, 900)
		self.assertEqual(len(self.avisos), 1)
		self.assertIn("deixou de informar o preço de Bitcoin", self.avisos[0])
		self.assertIn("sem verificação desde", s.alertas.estado(s.alertas.lista[0]))

	def test_real(self):
		s = self.iniciar("BRL")
		a = self.criar(s, "266000")  # 45.700 x 5,80 = 265.060
		self.assertIn("câmbio do dia da Frankfurter", s.alertas.aviso_de_cambio(a))
		self.preco("XBTUSD", "46000")  # 266.800
		self.andar(s, 35)
		self.assertEqual(self.avisos, ["Alerta: Bitcoin chegou a 266.800 reais. Seu alvo era 266.000 reais."])
		self.assertFalse([u for u in self.net.pedidos if "coingecko" in u])


class Pausas(Base):
	def intervalos(self):
		return [u.split("pair=")[1] for u in self.net.pedidos if "OHLC" in u]

	def test_menor_vela_que_cobre_tudo(self):
		for segundos, minutos in ((6 * MIN, 1), (11 * HORA, 1), (13 * HORA, 5), (59 * HORA, 5), (3 * DIA, 15), (14 * DIA, 30),
				(29 * DIA, 60), (100 * DIA, 240), (700 * DIA, 1440), (900 * DIA, 10080)):
			agora = 1800000000
			self.assertEqual(ale.intervalo_para(agora - segundos, agora), minutos, segundos)
			self.assertLessEqual(agora // (minutos * 60) - (agora - segundos) // (minutos * 60) + 1, 720)

	def test_atingido_e_desfeito(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.andar(s, 60)
		t = self.hora[0]
		self.preco("XBTUSD", "46050", t + HORA)
		self.preco("XBTUSD", "45700", t + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 10)
		self.assertEqual(self.avisos, ["Enquanto os alertas estavam parados, Bitcoin chegou a 46.050 dólares. "
			"Seu alvo era 46.000 dólares. Agora está em 45.700 dólares."])
		self.assertEqual(self.intervalos(), ["XBTUSD&interval=1"])
		d = s.alertas.disparos[0]
		self.assertTrue(d["pausa"])
		self.assertLessEqual(abs(d["quando"] - (t + HORA)), 60)
		self.assertIn("por volta das", linhas.LinhaDisparo(s, d).campos()[0][2])
		self.andar(s, 300)
		self.assertEqual(len(self.avisos), 1)

	def test_ainda_cumprido_ao_voltar_uma_mensagem_so(self):
		for repetir in (False, True):
			with self.subTest(repetir=repetir):
				del self.avisos[:]
				s = self.iniciar()
				self.criar(s, "46000", repetir=repetir)
				self.preco("XBTUSD", "46300", self.hora[0] + HORA)
				self.dormir(2 * HORA)
				self.andar(s, 300)
				self.assertEqual(len(self.avisos), 1, self.avisos)
				self.assertIn("Agora está em 46.300 dólares.", self.avisos[0])
				self.assertEqual(len(s.alertas.lista), int(repetir))

	def test_nao_atingido(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		self.preco("XBTUSD", "45999", self.hora[0] + HORA)
		self.preco("XBTUSD", "45700", self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 60)
		self.assertEqual((self.avisos, s.alertas.estado(a)), ([], "ativo"))
		self.preco("XBTUSD", "46010")
		self.andar(s, 35)
		self.assertTrue(self.avisos[0].startswith("Alerta:"))

	def test_pausa_curta_nao_consulta_o_passado(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.dormir(4 * MIN)
		self.andar(s, 10)
		self.assertEqual(self.intervalos(), [])

	def test_varios_dias_com_nvda_fechado(self):
		s = self.iniciar()
		self.criar(s, "45000", ale.DESCE)
		t = self.hora[0]
		self.preco("XBTUSD", "44800", t + 2 * DIA)
		self.preco("XBTUSD", "45600", t + 2 * DIA + HORA)
		s = self.reiniciar(s)
		self.dormir(5 * DIA)
		s = self.reiniciar(s)
		self.andar(s, 10)
		self.assertEqual(self.intervalos(), ["XBTUSD&interval=15"])
		self.assertIn("Bitcoin caiu a 44.800 dólares", self.avisos[0])
		self.assertEqual(len(dados.Dados(s.dados.caminho).disparos), 1)

	def test_criado_pouco_antes_da_suspensao(self):
		# O preco passou do alvo antes de o alerta existir, dentro da mesma vela de 1 minuto.
		s = self.iniciar()
		self.preco("XBTUSD", "46500", self.hora[0] - 10)
		self.preco("XBTUSD", "45700", self.hora[0] - 5)
		self.criar(s, "46000")
		self.dormir(HORA)
		self.andar(s, 10)
		self.assertEqual(self.intervalos(), ["XBTUSD&interval=1"])
		self.assertEqual(self.avisos, [])

	def test_vela_de_borda_em_duvida_nao_afirma(self):
		# Dentro da vela de 15 minutos em que houve a ultima verificacao: nao se sabe se foi antes.
		s = self.iniciar()
		self.criar(s, "46000")
		self.preco("XBTUSD", "46500", self.hora[0] + 5)
		self.preco("XBTUSD", "45700", self.hora[0] + 10)
		self.dormir(4 * DIA)
		self.andar(s, 10)
		self.assertEqual(self.avisos, [])

	def test_pausado_pela_pessoa_nao_entra(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		s.alertas.pausar(a, True)
		self.preco("XBTUSD", "46500", self.hora[0] + HORA)
		self.preco("XBTUSD", "45700", self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 60)
		s.alertas.pausar(a, False)
		self.andar(s, 60)
		self.assertEqual((self.avisos, self.intervalos()), ([], []))

	def test_uma_moeda_por_vez_e_uma_mensagem(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.criar(s, "46050")
		self.criar(s, "1400", item=ETH)
		for p, v, d in (("XBTUSD", "46100", "45700"), ("ETHUSD", "1410", "1344")):
			self.preco(p, v, self.hora[0] + HORA)
			self.preco(p, d, self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 10)
		self.assertEqual(sorted(self.intervalos()), ["ETHUSD&interval=1", "XBTUSD&interval=1"])
		self.assertEqual(len(self.avisos), 1)
		self.assertTrue(self.avisos[0].startswith("Enquanto os alertas estavam parados, 3 alvos foram atingidos."))

	def test_queda_de_rede_longa_confere_ao_voltar(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.net.cair = {"kraken": "conexao"}
		self.preco("XBTUSD", "46100", self.hora[0] + 10 * MIN)
		self.preco("XBTUSD", "45700", self.hora[0] + 15 * MIN)
		self.andar(s, 20 * MIN)
		self.net.cair = {}
		self.andar(s, 180)
		self.assertEqual(len(self.avisos), 3, self.avisos)
		self.assertIn("sem conexão", self.avisos[0])
		self.assertTrue(any("chegou a 46.100" in a for a in self.avisos[1:]))

	def test_ohlc_falha_e_depois_responde(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.preco("XBTUSD", "46100", self.hora[0] + HORA)
		self.preco("XBTUSD", "45700", self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		self.net.cair = {"OHLC": "tempo"}
		self.andar(s, 10)
		self.assertEqual(self.avisos, [])
		self.net.cair = {}
		self.andar(s, 60)
		self.assertEqual(len(self.avisos), 1)

	def test_ohlc_nao_responde_e_dito(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		self.dormir(3 * HORA)
		self.net.cair = {"OHLC": "tempo"}
		self.andar(s, 600)
		self.assertEqual(self.avisos, ["Não consegui conferir se o alvo de Bitcoin foi atingido enquanto os alertas "
			"estavam parados."])
		self.assertEqual(s.alertas.estado(a), "ativo")

	def test_ohlc_fora_do_ar_nao_segura_um_alvo_cumprido_agora(self):
		s = self.iniciar()
		self.criar(s, "46000")
		self.dormir(3 * HORA)
		self.net.cair = {"OHLC": "tempo"}
		self.preco("XBTUSD", "46100")
		self.andar(s, 90)
		self.assertEqual(self.avisos, ["Alerta: Bitcoin chegou a 46.100 dólares. Seu alvo era 46.000 dólares."])

	def test_repetido_so_conta_depois_de_rearmar_na_pausa(self):
		for volta, avisos in (("45900", 1), ("45000", 2)):
			with self.subTest(volta=volta):
				del self.avisos[:]
				s = self.iniciar()
				del s.alertas.lista[:]
				self.criar(s, "46000", repetir=True)
				self.preco("XBTUSD", "46100")
				self.andar(s, 35)
				t = self.hora[0]
				self.preco("XBTUSD", volta, t + HORA)
				self.preco("XBTUSD", "46200", t + 2 * HORA)
				self.preco("XBTUSD", "45900", t + 3 * HORA)
				self.dormir(4 * HORA)
				self.andar(s, 60)
				self.assertEqual(len(self.avisos), avisos, self.avisos)

	def test_convertido_entre_dolar_e_euro(self):
		# OKB so tem par em dolar. O euro sobe junto: em euro, o alvo nao foi atingido.
		s = self.iniciar("EUR")
		self.criar(s, "50", item=OKB)  # 50 / 1,0663 = 46,89 euros
		t = self.hora[0]
		self.preco("OKBUSD", "54", t + HORA)
		self.preco("EURUSD", "1.10", t + HORA)  # 49,09 euros
		self.preco("OKBUSD", "50", t + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 10)
		self.assertEqual(self.avisos, [])
		self.assertEqual(self.intervalos(), ["OKBUSD&interval=1", "EURUSD&interval=1"])
		self.preco("OKBUSD", "56", self.hora[0] + HORA)  # 50,91 euros
		self.preco("OKBUSD", "50", self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 40)
		self.assertEqual(len(self.avisos), 1)
		self.assertIn("OKB chegou a 50,91 euros", self.avisos[0])

	def test_real_diz_que_e_aproximado(self):
		s = self.iniciar("BRL")
		self.criar(s, "270000")
		self.preco("XBTUSD", "47000", self.hora[0] + HORA)
		self.preco("XBTUSD", "45700", self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		self.andar(s, 40)
		self.assertEqual(len(self.avisos), 1)
		self.assertIn("O valor desse período é aproximado, por causa do câmbio.", self.avisos[0])

	def test_editar_ou_excluir_durante_a_conferencia(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		self.preco("XBTUSD", "46100", self.hora[0] + HORA)
		self.preco("XBTUSD", "45700", self.hora[0] + 2 * HORA)
		self.dormir(3 * HORA)
		guardados = []
		with mock.patch.object(s, "pedir_ohlc", lambda *x: lambda fim: guardados.append(fim)):
			self.andar(s, 10)
		self.assertEqual(s.alertas.estado(a), "conferindo o período parado")
		s.alertas.excluir(a)
		guardados[0](None)
		self.assertEqual((self.avisos, s.alertas.disparos), ([], []))


class DiscoELinhas(Base):
	def test_arquivo_da_01_abre_sem_perder_nada(self):
		caminho = os.path.join(self.pasta.name, "dados.json")
		antigo = {"moeda": "EUR", "intervalo": 45, "chave": "abc", "falar_foco": True, "minima": "1",
			"favoritos": [{"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"}],
			"precos": {"bitcoin": {"valor": "40850", "moeda": "EUR", "momento": 1.0}}, "taxas": {"EUR": ["0.93", "2026-12-16"]}}
		with open(caminho, "w", encoding="utf-8") as f:
			json.dump(antigo, f)
		d = dados.Dados(caminho)
		self.assertEqual((d.moeda, d.intervalo, d.chave, d.falar_foco, len(d.favoritos)), ("EUR", 45, "abc", True, 1))
		self.assertEqual((d.alertas, d.disparos, d.som), ([], [], False))
		d.gravar()
		with open(caminho, encoding="utf-8") as f:
			novo = json.load(f)
		self.assertEqual({k: novo[k] for k in antigo}, antigo)

	def test_alertas_sobrevivem_ao_reinicio(self):
		s = self.iniciar()
		a = self.criar(s, "46000.5", repetir=True)
		b = self.criar(s, "1400", item=ETH)
		s.alertas.pausar(b, True)
		s2 = self.reiniciar(s)
		self.assertEqual(s2.alertas.lista, [a, b])
		self.preco("XBTUSD", "46010")
		self.andar(s2, 35)
		self.assertEqual(len(self.avisos), 1)

	def test_alerta_estragado_nao_derruba_os_outros(self):
		s = self.iniciar()
		self.criar(s, "46000")
		s.encerrar()
		with open(s.dados.caminho, encoding="utf-8") as f:
			d = json.load(f)
		bom = d["alertas"][0]
		d["alertas"] += [dict(bom, alvo="x"), dict(bom, alvo="-1"), dict(bom, sentido="?"), {}, 3, dict(bom, kraken={"EUR": 1})]
		with open(s.dados.caminho, "w", encoding="utf-8") as f:
			json.dump(d, f)
		self.assertEqual(len(dados.Dados(s.dados.caminho).alertas), 1)

	def test_linhas(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		l = linhas.LinhaAlerta(s, a)
		c = {k: v for k, _r, v in l.campos()}
		self.assertEqual(linhas.texto_inicial(l), "Bitcoin, subir até 46.000 dólares, ativo")
		self.assertEqual((c["preco"], c["falta"]), ("45.700 dólares", "300,00 dólares, 0,66%"))
		self.assertIn("Kraken, consultada às", l.falar_agora("preco"))
		self.assertEqual(linhas.fala_dos_alertas(s), "Bitcoin, subir até 46.000 dólares, ativo.")
		s.alertas.pausar_todos(True)
		self.assertEqual(linhas.fala_dos_alertas(s), "Nenhum alerta ativo. 1 alerta pausado.")
		s.alertas.pausar_todos(False)
		self.preco("XBTUSD", "46010")
		self.andar(s, 35)
		l = linhas.LinhaDisparo(s, s.alertas.disparos[0])
		self.assertIn("Bitcoin, subir até 46.000 dólares, disparou às ", linhas.texto_inicial(l))
		self.assertEqual([k for k, _r, _v in l.campos()], ["curta", "preco", "valor", "quando", "criado"])
		self.assertEqual(dict((k, v) for k, _r, v in l.campos())["preco"], "46.010 dólares")

	def test_editar(self):
		s = self.iniciar()
		a = self.criar(s, "46000")
		self.assertIn("O preço já está", s.alertas.editar(a, ale.SOBE, D(45000), False))
		self.assertEqual(a["alvo"], D(46000))
		self.assertEqual(s.alertas.editar(a, ale.DESCE, D(45000), True), "")
		self.assertEqual((a["alvo"], a["repetir"], len(s.alertas.lista)), (D(45000), True, 1))


if __name__ == "__main__":
	unittest.main()
