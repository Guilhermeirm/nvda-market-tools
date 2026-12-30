# -*- coding: utf-8 -*-
# Abre as janelas de verdade, com wx, sem o NVDA. Sem wxPython instalado, e pulado.
import logging
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import simulador as sim  # noqa: E402

try:
	import wx
except ImportError:
	wx = None

logging.getLogger("marketTools").setLevel(logging.CRITICAL)


def preparar():
	app = wx.App()
	quadro = wx.Frame(None)
	menu = wx.Menu()
	quadro.sysTrayIcon = types.SimpleNamespace(toolsMenu=menu, Bind=quadro.Bind)
	quadro.prePopup = quadro.postPopup = lambda: None

	class Painel(wx.Panel):
		def __init__(self, pai):
			super().__init__(pai)
			s = wx.BoxSizer(wx.VERTICAL)
			self.makeSettings(s)
			self.SetSizer(s)

	class Ajuda:
		def __init__(self, pai, sizer):
			self.pai, self.sizer = pai, sizer

		def addItem(self, c):
			self.sizer.Add(c)
			return c

		def addLabeledControl(self, rotulo, classe, **k):
			self.sizer.Add(wx.StaticText(self.pai, label=rotulo))
			c = classe(self.pai, **k)
			self.sizer.Add(c)
			return c
	dialogo = type("D", (), {"categoryClasses": []})
	sim._modulo("gui.settingsDialogs", SettingsPanel=Painel, NVDASettingsDialog=dialogo)
	sim._modulo("gui.guiHelper", BoxSizerHelper=Ajuda)
	sim._modulo("gui.nvdaControls", SelectOnFocusSpinCtrl=wx.SpinCtrl)
	sim._modulo("gui", mainFrame=quadro, guiHelper=sys.modules["gui.guiHelper"],
		nvdaControls=sys.modules["gui.nvdaControls"], settingsDialogs=sys.modules["gui.settingsDialogs"])
	sim._modulo("tones", beep=lambda *a: sim.falas.append("[som]"))
	sim._modulo("globalPluginHandler", GlobalPlugin=type("GP", (), {"__init__": lambda s: None, "terminate": lambda s: None}))
	sim._modulo("scriptHandler", script=lambda **k: (lambda f: (setattr(f, "gesto", k.get("gesture")), f)[1]))
	sim._modulo("globalVars", appArgs=types.SimpleNamespace(secure=False, configPath=""))
	return app, quadro, dialogo


@unittest.skipIf(wx is None, "sem wxPython")
class Janelas(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.app, cls.quadro, cls.dialogo = preparar()
		cls.quadro.Show()

	def setUp(self):
		import globalVars
		from marketToolsLib import rede
		self.pasta = tempfile.TemporaryDirectory()
		globalVars.appArgs.configPath, globalVars.appArgs.secure = self.pasta.name, False
		self.net = sim.Internet()
		for alvo, nome, valor in ((rede, "baixar_json", self.net), (rede.Ritmo, "esperar", lambda s: None)):
			p = mock.patch.object(alvo, nome, valor)
			p.start()
			self.addCleanup(p.stop)
		import marketTools
		self.mod = marketTools
		sim.falas.clear()
		sim.copiados.clear()
		self.plugin = None

	def tearDown(self):
		if self.plugin:
			self.plugin.terminate()
		self.esperar(0.05)
		self.pasta.cleanup()

	def esperar(self, s=0.6):
		# MainLoop de verdade, encerrado por um relogio.
		wx.CallLater(int(s * 1000), self.app.ExitMainLoop)
		self.app.MainLoop()

	def abrir(self, moeda="EUR"):
		self.plugin = self.mod.GlobalPlugin()
		self.plugin._servico.dados.moeda = moeda
		self.plugin._abrir()
		self.esperar()
		self.j = self.plugin._janela
		return self.j

	def tecla(self, codigo, foco=None, shift=False, ctrl=False):
		e = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
		e.SetKeyCode(codigo)
		e.SetShiftDown(shift)
		e.SetControlDown(ctrl)
		with mock.patch.object(self.j, "FindFocus", lambda: foco or self.j.lista_atual()):
			self.j._tecla(e)
		return e

	def test_primeira_abertura_pergunta_a_moeda(self):
		self.plugin = self.mod.GlobalPlugin()
		self.plugin._falar_favoritos()
		self.assertIn("escolher a moeda padrão", sim.falas[-1])
		with mock.patch("wx.SingleChoiceDialog.ShowModal", lambda s: wx.ID_CANCEL):
			self.plugin._abrir()
		self.assertIsNone(self.plugin._janela)
		with mock.patch("wx.SingleChoiceDialog.ShowModal", lambda s: wx.ID_OK):
			self.plugin._abrir()
		self.assertEqual(self.plugin._servico.moeda, "EUR")
		self.assertTrue(self.plugin._janela)
		self.esperar(0.1)

	def test_navegacao(self):
		j = self.abrir()
		self.assertEqual(j._aba(), "favoritos")
		self.assertIn("Nenhum favorito", j.l_favoritos.GetItemText(0))
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		l = j.l_criptos
		self.assertEqual(j._aba(), "criptos")
		self.assertEqual(l.GetItemCount(), 6)
		self.assertEqual(l.GetItemText(1), "Ethereum, 1.260,77 euros, caiu 2,8%")
		self.tecla(wx.WXK_RIGHT)
		self.assertEqual(sim.falas[-1], "em 7 dias: caiu 3,9%")
		# Ao trocar de moeda, continua na mesma informacao.
		l.Focus(1)
		self.esperar(0.1)
		self.assertEqual(l.GetItemText(1), "Ethereum, em 7 dias: caiu 1,8%")
		self.assertIn("não calculado", l.GetItemText(3))
		self.tecla(wx.WXK_LEFT)
		self.assertEqual(sim.falas[-1], "Ethereum, 1.260,77 euros, caiu 2,8%")
		self.tecla(wx.WXK_LEFT)
		for _i in range(12):
			self.tecla(wx.WXK_RIGHT)
		self.assertTrue(sim.falas[-1].startswith("fonte: Kraken, consultada às"), sim.falas[-1])
		self.tecla(wx.WXK_TAB, ctrl=True, shift=True)
		self.assertEqual(j._aba(), "favoritos")
		self.tecla(wx.WXK_ESCAPE)
		self.esperar(0.1)
		self.assertFalse(self.plugin._janela)
		self.plugin._abrir()
		self.assertTrue(self.plugin._janela)

	def test_linha_em_foco_nao_e_reescrita(self):
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		l = j.l_criptos
		antes = [l.GetItemText(i) for i in range(2)]
		falas = len(sim.falas)
		for codigo in ("XXBTZEUR", "XETHZEUR"):
			j.s.ticker[codigo]["ultimo"] *= 2
		with mock.patch.object(l, "HasFocus", lambda: True):
			j._chegou()
		self.assertEqual(l.GetItemText(0), antes[0])
		self.assertNotEqual(l.GetItemText(1), antes[1])
		self.assertEqual(len(sim.falas), falas)

	def _criptos_com_foco(self):
		"""Aba Criptos, com a lista achando que tem o foco e consulta a cada segundo."""
		j = self.abrir()
		j.s.dados.intervalo = 1
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		p = mock.patch.object(j.l_criptos, "HasFocus", lambda: True)
		p.start()
		self.addCleanup(p.stop)
		j.l_criptos.Focus(0)
		self.esperar(0.2)
		sim.falas.clear()
		return j, j.l_criptos

	def _preco(self, pedido, valor):
		self.net.kraken[pedido] = (self.net.kraken[pedido][0], valor) + self.net.kraken[pedido][2:]

	def test_atualiza_sozinha_em_silencio_e_espaco_fala(self):
		j, l = self._criptos_com_foco()
		antes = l.GetItemText(0)
		self._preco("XBTEUR", "45000")
		self._preco("ETHEUR", "1400")
		self.esperar(3)  # sem F5
		self.assertTrue(l.GetItemText(1).startswith("Ethereum, 1.400,00 euros"), l.GetItemText(1))
		self.assertEqual(l.GetItemText(0), antes)
		self.assertEqual(sim.falas, [])
		self.tecla(wx.WXK_SPACE)
		self.assertTrue(sim.falas[-1].startswith("Bitcoin, 45.000 euros, subiu 6,4%. Kraken, consultada às"), sim.falas)
		self.assertEqual((len(sim.falas), l.GetFocusedItem(), l.GetItemText(0)), (1, 0, antes))

	def _vigiar(self, l):
		"""Anota cada linha reescrita na tela."""
		escritas, original = [], l.SetItemText
		p = mock.patch.object(l, "SetItemText", lambda i, texto: (escritas.append(i), original(i, texto)))
		p.start()
		self.addCleanup(p.stop)
		return escritas

	def _novo_preco(self, j, pedido, valor):
		from decimal import Decimal
		self._preco(pedido, valor)  # e tambem o que uma consulta nova devolveria
		j.s.ticker[self.net.kraken[pedido][0]]["ultimo"] = Decimal(valor)

	def _lista_parada(self):
		"""Criptos com foco e sem consultas no meio, para controlar cada mudanca."""
		j, l = self._criptos_com_foco()
		j.relogio.Stop()
		self.esperar(1.2)
		sim.falas.clear()
		return j, l, self._vigiar(l)

	def test_linha_deixada_espera(self):
		j, l, escritas = self._lista_parada()
		antes = l.GetItemText(0)
		self._novo_preco(j, "XBTEUR", "45000")
		j._redesenhar()
		self.assertNotIn(0, escritas)
		l.Focus(1)
		self.esperar(0.1)
		self.assertNotIn(0, escritas)
		# Durante a espera nenhum caminho reescreve: nem preco novo, nem definir.
		self._novo_preco(j, "XBTEUR", "46000")
		j._chegou()
		l.atualizar()
		self.esperar(0.1)
		self.assertNotIn(0, escritas)
		self.assertEqual(l.GetItemText(0), antes)
		self.esperar(0.6)
		self.assertEqual(escritas.count(0), 1)
		self.assertTrue(l.GetItemText(0).startswith("Bitcoin, 46.000 euros"))
		self.assertEqual(sim.falas, [])

	def test_mover_durante_a_espera(self):
		j, l, escritas = self._lista_parada()
		l.Focus(1)
		self.esperar(0.05)
		l.mover(1)
		self.assertNotIn(0, escritas)
		self.assertIn(2, escritas)
		self.esperar(0.7)
		self.assertTrue(l.GetItemText(0).startswith("Bitcoin, em 7 dias"))

	def test_varias_setas_rapidas(self):
		j, l, escritas = self._lista_parada()
		for p in ("XBTEUR", "ETHEUR", "OKBUSD"):
			self._novo_preco(j, p, "7000")
		for i in (1, 2, 3):
			l.Focus(i)
			self.esperar(0.2)  # menos que a espera: ela recomeca a cada troca
		self.assertEqual(escritas, [])
		self.esperar(0.7)
		self.assertEqual(sorted(escritas), [0, 1, 2])
		self.assertEqual([l.GetItemText(i) for i in range(6)], [l.texto(i) for i in range(6)])

	def test_descer_e_voltar(self):
		j, l, escritas = self._lista_parada()
		self._novo_preco(j, "XBTEUR", "45000")
		l.Focus(1)
		self.esperar(0.1)
		l.Focus(0)
		self.esperar(0.8)
		self.assertNotIn(0, escritas)
		l.Focus(1)  # ao sair de vez, ela e corrigida
		self.esperar(0.7)
		self.assertEqual(escritas.count(0), 1)

	def test_sair_com_tab_e_fechar_na_espera(self):
		j, l, escritas = self._lista_parada()
		self._novo_preco(j, "XBTEUR", "45000")
		with mock.patch.object(l, "HasFocus", lambda: False):
			l.ProcessEvent(wx.FocusEvent(wx.wxEVT_KILL_FOCUS, l.GetId()))
			self.esperar(0.1)
			j._chegou()
			self.assertNotIn(0, escritas)
			self.esperar(0.7)
			self.assertEqual(escritas.count(0), 1)
			self.assertEqual(sim.falas, [])
			l.ProcessEvent(wx.FocusEvent(wx.wxEVT_KILL_FOCUS, l.GetId()))
			self._novo_preco(j, "XBTEUR", "47000")
			del escritas[:]
			self.assertTrue(l._relogio.IsRunning())
			with mock.patch("sys.excepthook") as erro:
				j.Close()
				self.assertFalse(l and l._relogio.IsRunning())
				self.esperar(0.8)
			self.assertFalse(erro.called)
		self.assertEqual(escritas, [])

	def test_remontar_esquece_a_espera(self):
		j, l, escritas = self._lista_parada()
		l.Focus(3)
		self.esperar(0.05)
		self.assertTrue(l._deixadas)
		j.c_busca.SetValue("bit")
		self.assertEqual(l.GetItemCount(), 1)
		self.assertFalse(l._deixadas or l._relogio.IsRunning())
		self.esperar(0.7)
		self.assertEqual(escritas, [])

	def test_fechar_o_historico_na_espera(self):
		from marketToolsLib import telas
		j = self.abrir()
		saida = []
		j.s.historico({"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"}, 7, lambda r, e, f: saida.append(r))
		self.esperar()
		d = telas.HistoricoDialog(j, j.s, None, "Bitcoin", saida[0], "EUR")
		d.Show()
		d.lista.Focus(1)
		self.esperar(0.05)
		self.assertTrue(d.lista._relogio.IsRunning())
		with mock.patch("sys.excepthook") as erro:
			d.Destroy()
			self.esperar(0.8)
		self.assertFalse(erro.called)

	def test_mesmos_textos_nas_duas_abas_e_ordem_fixa(self):
		j = self.abrir()
		j.s.dados.intervalo = 1
		j.s.alternar_favorito({"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"})
		self.net.cair = {"kraken": "tempo"}  # comeca na CoinGecko
		j.s.ticker.clear()
		j.s.velas.clear()
		self.tecla(wx.WXK_TAB, ctrl=True)
		j.c_ordem.SetSelection(2)  # as que mais cairam
		j._filtrar()
		f, c = j.l_favoritos, j.l_criptos
		for lista in (f, c):  # a linha em foco nao e reescrita; aqui interessa o texto de todas
			p = mock.patch.object(lista, "HasFocus", lambda: False)
			p.start()
			self.addCleanup(p.stop)
		ordem = [l.chave for l in c.linhas]
		self.assertEqual(ordem[0], ("cripto", "bitcoin"))

		def conferir():
			for campo in ("curta", "var7", "fonte"):
				f.campo = c.campo = campo
				j._redesenhar()
				self.assertEqual(f._na_tela[0], c._na_tela[0])
			self.assertEqual([l.chave for l in c.linhas], ordem)
			return c._na_tela[0]
		self.esperar(0.8)  # as falhas simuladas chegam e a linha deixada e corrigida
		self.assertGreater(j.s._saude["kraken"]["bloqueada_ate"], time.time())
		self.assertIn("CoinGecko", conferir())
		self.net.cair = {}
		j.s._saude["kraken"]["bloqueada_ate"] = 0
		self._preco("XBTEUR", "43000")  # na Kraken, subiu: a ordem escolhida nao muda
		self.esperar(3)
		self.assertIn("Kraken", conferir())
		self._preco("XBTEUR", "44000")
		self.esperar(2.5)
		conferir()
		f.campo = c.campo = "curta"
		j._redesenhar()
		self.assertTrue(c.GetItemText(0).startswith("Bitcoin, 44.000 euros"), c.GetItemText(0))
		self.assertEqual(f.GetItemText(0), c.GetItemText(0))

	def test_opcao_de_falar_a_moeda_em_foco(self):
		from decimal import Decimal
		j, l = self._criptos_com_foco()
		j.s.dados.falar_foco, j.s.dados.minima = True, Decimal(1)
		self._preco("XBTEUR", "41000")  # 0,4%: pouco
		self._preco("ETHEUR", "2000")   # muito, mas fora de foco
		self.esperar(2.5)
		self.assertEqual(sim.falas, [])
		self._preco("XBTEUR", "41300")  # 1,1% somando desde o ultimo preco ouvido
		self.esperar(2.5)
		self.assertEqual(sim.falas, ["Bitcoin, 41.300 euros, caiu 2,3%"])

	def test_trocar_de_fonte_nao_fala(self):
		from decimal import Decimal
		j, l = self._criptos_com_foco()
		j.s.dados.falar_foco, j.s.dados.minima = True, Decimal("0.1")
		self.net.cair = {"kraken": "tempo"}
		j.s.mercado["bitcoin"]["preco"] = Decimal(50000)
		j.s.ticker.clear()
		l.atualizar()
		self.assertEqual(sim.falas, [])

	def test_creditos(self):
		from marketToolsLib import telas, textos
		j = self.abrir()

		def todos(w):
			for f in w.GetChildren():
				yield f
				yield from todos(f)
		controles = [c for c in todos(j)]
		for c in controles:
			if isinstance(c, (wx.StaticText, wx.TextCtrl)):
				texto = c.GetValue() if isinstance(c, wx.TextCtrl) else c.GetLabel()
				self.assertNotRegex(texto, "CoinGecko|Kraken|Fontes")
		credito = [c for c in controles if isinstance(c, telas.LinhaDesenhada)]
		self.assertEqual([c._texto for c in credito], ["Powered by CoinGecko. Market Data: Kraken"])
		self.assertTrue(credito[0].IsShownOnScreen())
		self.assertGreater(credito[0].GetSize().width, 100)
		self.assertGreaterEqual(credito[0].GetFont().GetPointSize(), 10)  # pedido nos termos da CoinGecko
		self.assertFalse(credito[0].AcceptsFocusFromKeyboard() or credito[0].CanAcceptFocus())
		# Na ordem do Tab, depois das abas so ha os dois botoes.
		diretos = [c for c in j.GetChildren() if c.CanAcceptFocusFromKeyboard()]
		self.assertEqual([c.GetLabel() for c in diretos if isinstance(c, wx.Button)], ["Fontes e avisos", "&Fechar"])
		self.assertEqual(len(diretos), 3)
		vistos, focos = [], []
		with mock.patch("wx.Dialog.ShowModal", lambda d: vistos.append((d._texto.GetValue(), d.GetEscapeId()))), \
				mock.patch.object(j.b_fontes, "SetFocus", lambda: focos.append("botao")):
			j.b_fontes.Command(wx.CommandEvent(wx.wxEVT_BUTTON, j.b_fontes.GetId()))
		self.assertEqual(vistos, [(textos.CREDITOS, wx.ID_CANCEL)])
		self.assertEqual(focos, ["botao"])

	def test_consultando_vira_preco_falado(self):
		from marketToolsLib import linhas, telas
		j = self.abrir()
		self.net.cair = {"kraken": "tempo", "coingecko": "tempo"}
		s = j.s
		s.dados.favoritos.append({"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"})
		s.mercado.clear()
		l = telas.ListaLateral(j, [linhas.linha_de(s, s.favoritos[0])])
		self.assertEqual(l.GetItemText(0), "Bitcoin, consultando")
		s.ticker["XXBTZEUR"] = {"ultimo": 1000, "meio": 1000, "max24": 1, "min24": 1, "volume24": 1, "consultado": time.time(), "desde": 0}
		from decimal import Decimal
		s.ticker["XXBTZEUR"]["ultimo"] = Decimal(1000)
		with mock.patch.object(l, "HasFocus", lambda: True):
			l.atualizar()
			l.atualizar()
		self.assertEqual([f for f in sim.falas if "1.000" in f], ["Bitcoin, 1.000,00 euros"])

	def test_filtros_e_busca(self):
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()

		def nomes():
			return [x.nome for x in j.l_criptos.linhas]
		j.c_busca.SetValue("gato")
		self.assertEqual(nomes(), ["Gató"])
		self.tecla(wx.WXK_RETURN, j.c_busca)
		j._limpar_filtros()
		j.c_ordem.SetSelection(1)
		j._filtrar()
		self.assertEqual(nomes(), ["Gató", "Lighter", "BinanceLife"])
		j.c_ordem.SetSelection(2)
		j._filtrar()
		self.assertEqual(nomes(), ["Bitcoin", "Ethereum"])
		j._limpar_filtros()
		j.c_de.SetValue("1")
		j.c_ate.SetValue("1.300")
		self.assertEqual(nomes(), ["Ethereum", "OKB", "Lighter"])
		j._limpar_filtros()
		j.c_busca.SetValue("nova")
		self.assertIn("Nenhuma das 100 maiores", nomes()[0])
		self.tecla(wx.WXK_RETURN, j.c_busca)
		self.esperar()
		self.assertEqual(nomes(), ["Nova"])
		j.c_busca.SetValue("zzzz")
		self.tecla(wx.WXK_RETURN, j.c_busca)
		self.esperar()
		self.assertEqual(nomes(), ["Nenhuma moeda encontrada."])

	def test_acoes(self):
		from marketToolsLib import telas
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		l = j.l_criptos
		btc, lit = l.linhas[0], l.linhas[3]
		self.assertEqual([a for a, _r in j.acoes_de(btc)], ["favorito", "alerta", "historico", "comparar", "copiar",
			"copiar_tudo", "sobre"])
		self.assertIn(("semana", "Calcular &7 dias"), j.acoes_de(lit))
		with mock.patch.object(j, "PopupMenu") as popup:
			self.tecla(wx.WXK_RETURN)
		self.assertEqual(popup.call_count, 1)
		j.executar("semana", lit, "var7", "")
		self.esperar(1)
		self.assertIn("Lighter, em 7 dias: caiu 20,0%", sim.falas)
		self.assertNotIn("semana", [a for a, _r in j.acoes_de(lit)])
		j.executar("copiar", btc, "curta", "texto ouvido")
		j.executar("copiar_tudo", btc, "curta", "")
		self.assertEqual(sim.copiados[0], "texto ouvido")
		self.assertEqual(len(sim.copiados[1].splitlines()), 8)
		j.executar("favorito", btc, "curta", "")
		self.esperar()
		self.assertEqual(j.l_favoritos.linhas[0].nome, "Bitcoin")
		self.assertEqual(j.l_favoritos.GetItemText(0), "Bitcoin, 40.850 euros, caiu 3,4%")
		vistos = []

		def modal(d):
			vistos.append((d.GetTitle(), d))
			if isinstance(d, telas.HistoricoDialog):
				vistos.append([d.lista.GetItemText(i) for i in range(d.lista.GetItemCount())])
				d.lista.Focus(1)
				d.lista.mover(1)
			else:
				vistos.append(d._texto.GetValue())
			return wx.ID_CANCEL
		with mock.patch("wx.Dialog.ShowModal", modal):
			j.executar("sobre", btc, "volume", "")
			j.executar("historico", btc, "curta", "")
			self.esperar(1)
		self.assertIn("primeira criptomoeda", vistos[1])
		self.assertIn("A informação em que você estava:\nVolume em 24 horas:", vistos[1])
		self.assertEqual(len(vistos[3]), 8)
		self.assertTrue(vistos[3][0].startswith("Resumo: em 7 dias, Bitcoin caiu 3,9%"), vistos[3][0])
		self.assertTrue(vistos[3][1].startswith("hoje, "), vistos[3][1])
		self.assertTrue(any(f.startswith("abertura: ") for f in sim.falas))
		self.assertFalse(j._ocupada)
		j.executar("favorito", j.l_favoritos.linhas[0], "curta", "")
		self.esperar()
		self.assertIn("Nenhum favorito", j.l_favoritos.GetItemText(0))

	def _alerta(self, j, linha, valor, sentido=0, repetir=False):
		"""Enter, Criar alerta, preencher e OK. Devolve o que a janela mostrou."""
		vistos = []

		def modal(d):
			vistos.append((d.GetTitle(), d._preco.GetValue(), d.c_repetir.GetValue(), d.c_valor.GetValue()))
			d.c_sentido.SetSelection(sentido)
			d.c_valor.SetValue(valor)
			d.c_repetir.SetValue(repetir)
			with mock.patch.object(d, "EndModal", lambda r: vistos.append(r)):
				d._ok(None)
			return wx.ID_OK
		with mock.patch("wx.Dialog.ShowModal", modal):
			j.executar("alerta" if linha.item else "editar", linha, "curta", "")
			self.esperar(0.6)
		return vistos

	def _responder(self, resposta):
		p = mock.patch("wx.Dialog.ShowModal", lambda d: resposta)
		p.start()
		self.addCleanup(p.stop)
		return p

	def test_alertas_do_comeco_ao_fim(self):
		from marketToolsLib import linhas
		j = self.abrir()
		j.s.dados.intervalo = 1
		relogio = self.plugin._relogio
		self.assertFalse(relogio.IsRunning())
		self.assertIn("Nenhum alerta", j.l_alertas.GetItemText(0))
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		btc, lit = j.l_criptos.linhas[0], j.l_criptos.linhas[3]
		# Recusas: moeda sem par, valor invalido e alvo ja cumprido.
		self.assertEqual(self._alerta(j, lit, "3"), [])
		self.assertIn("não aceita alerta", sim.falas[-1])
		self.assertEqual(self._alerta(j, btc, "abc"), [("Criar alerta: Bitcoin", "40.850 euros", False, "")])
		self.assertIn("Digite um valor", sim.falas[-1])
		self._alerta(j, btc, "40000")
		self.assertIn("O preço já está em 40.850 euros", sim.falas[-1])
		self.assertFalse(relogio.IsRunning())
		# Criar, com ponto de milhar e virgula.
		self.assertEqual(self._alerta(j, btc, "41.000,50")[-1], wx.ID_OK)
		self.assertEqual(sim.falas[-1], "Alerta criado: Bitcoin, subir até 41.000,50 euros")
		self.assertTrue(relogio.IsRunning())
		self.assertFalse(j._ocupada)
		# Acompanhamento: linha, menu, editar, pausar.
		for _i in range(2):
			self.tecla(wx.WXK_TAB, ctrl=True)
		self.assertEqual(j._aba(), "alertas")
		l = j.l_alertas
		self.assertEqual(l.GetItemText(0), "Bitcoin, subir até 41.000,50 euros, ativo")
		self.assertEqual([a for a, _r in j.acoes_de(l.linhas[0])], ["pausar", "editar", "excluir", "copiar", "copiar_tudo"])
		self.assertEqual(self._alerta(j, l.linhas[0], "41000")[0], ("Editar alerta: Bitcoin", "40.850 euros", False, "41.000,50"))
		self.assertEqual(j.s.alertas.lista[0]["alvo"], 41000)
		j.executar("pausar", l.linhas[0], "curta", "")
		self.esperar(0.4)
		self.assertIn("pausado", l.texto(0))
		self.assertFalse(relogio.IsRunning())
		self.assertEqual(j.b_pausar.GetLabel(), "&Retomar todos")
		j._pausar_todos()
		self.assertTrue(relogio.IsRunning())
		# Dispara com a janela aberta: sem abrir nada, e a linha passa para o historico.
		foco = mock.patch.object(j.l_criptos, "SetFocus", side_effect=AssertionError)
		foco.start()
		self.addCleanup(foco.stop)
		self._preco("XBTEUR", "41010")
		self.esperar(2.5)
		self.assertIn("Alerta: Bitcoin chegou a 41.010 euros. Seu alvo era 41.000 euros.", sim.falas)
		self.assertFalse(relogio.IsRunning())
		self.assertIsInstance(l.linhas[0], linhas.LinhaDisparo)
		# Delete pergunta; "Nao" mantem, "Sim" exclui.
		r = self._responder(wx.ID_NO)
		self.tecla(wx.WXK_DELETE)
		self.assertEqual(len(j.s.alertas.disparos), 1)
		r.stop()
		self._responder(wx.ID_YES)
		self.tecla(wx.WXK_DELETE)
		self.assertEqual(j.s.alertas.disparos, [])
		self.assertIn("Nenhum alerta", l.GetItemText(0))

	def test_botoes_do_acompanhamento(self):
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		for valor in ("41000", "42000"):
			self._alerta(j, j.l_criptos.linhas[0], valor)
		r = self._responder(wx.ID_NO)
		j._pausar_todos()
		self.assertEqual(len(j.s.alertas.ligados()), 2)
		r.stop()
		self._responder(wx.ID_YES)
		j._pausar_todos()
		self.assertEqual(j.s.alertas.ligados(), [])
		j._limpar_historico()
		self.assertIn("já está vazio", sim.falas[-1])
		from decimal import Decimal
		a = j.s.alertas.lista[0]
		j.s.alertas._registrar(a, Decimal(41000), time.time(), 0, False)
		j._limpar_historico()
		self.assertEqual((j.s.alertas.disparos, len(j.s.alertas.lista)), ([], 1))

	def test_confirmacao_fecha_com_escape(self):
		from marketToolsLib import telas
		j = self.abrir()
		d = telas.ConfirmarDialog(j, "t", "pergunta?")
		self.assertEqual(d.GetEscapeId(), wx.ID_NO)
		self.assertEqual(d.GetDefaultItem().GetId(), wx.ID_NO)
		d.Destroy()

	def test_janela_fechada_e_desligar(self):
		self.mod.PASSO_DOS_ALERTAS, antigo = 200, self.mod.PASSO_DOS_ALERTAS
		self.addCleanup(setattr, self.mod, "PASSO_DOS_ALERTAS", antigo)
		j = self.abrir()
		j.s.dados.intervalo, j.s.dados.som = 1, True
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		self._alerta(j, j.l_criptos.linhas[0], "41000", repetir=True)
		j.Close()
		self.esperar(0.3)
		self.assertTrue(self.plugin._relogio.IsRunning())
		del self.net.pedidos[:]
		sim.falas.clear()
		self._preco("XBTEUR", "41010")
		self.esperar(1.8)
		self.assertEqual(sim.falas, ["[som]", "Alerta: Bitcoin chegou a 41.010 euros. Seu alvo era 41.000 euros."])
		self.assertTrue(self.net.pedidos)
		self.assertTrue(all("Ticker?pair=XBTEUR" in u for u in self.net.pedidos), self.net.pedidos)
		self.plugin.script_falarAlertas(None)
		self.esperar(0.1)
		self.assertIn("Bitcoin, subir até 41.000 euros", sim.falas[-1])
		# Desligar: nada continua rodando.
		import threading
		relogio, plugin = self.plugin._relogio, self.plugin
		plugin.terminate()
		self.plugin = None
		del self.net.pedidos[:]
		self.esperar(1.5)
		self.assertFalse(relogio.IsRunning())
		self.assertEqual(self.net.pedidos, [])
		self.assertFalse([t for t in threading.enumerate() if t.name.startswith("marketTools")])
		# Ao ligar de novo, o alerta gravado volta a ser verificado sem abrir a janela.
		self.plugin = self.mod.GlobalPlugin()
		self.assertTrue(self.plugin._relogio.IsRunning())
		self.esperar(1)
		self.assertTrue(self.net.pedidos)

	def test_escolher_informacoes(self):
		from marketToolsLib import telas
		j = self.abrir()
		d = telas.InformacoesDialog(j, j.s.dados.informacoes)
		l = d.lista
		escritas = self._vigiar(l)
		p = mock.patch.object(l, "HasFocus", lambda: True)
		p.start()
		self.addCleanup(p.stop)
		self.assertEqual((l.GetItemCount(), l.GetItemText(0), l.GetItemText(1)), (15, "preço e 24 horas, mostrada", "em 1 hora, escondida"))

		def tecla(codigo, alt=False):
			e = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
			e.SetKeyCode(codigo)
			e.SetAltDown(alt)
			self.assertTrue(l.tecla(e))
		sim.falas.clear()
		tecla(wx.WXK_SPACE)  # a primeira nao se esconde
		tecla(wx.WXK_DOWN, True)
		self.assertEqual(len([f for f in sim.falas if "sempre em primeiro" in f]), 2)
		l.Focus(7)
		self.esperar(0.1)
		sim.falas.clear()
		tecla(wx.WXK_SPACE)
		self.assertEqual(sim.falas, ["média de 50 dias, mostrada, posição 8 de 15"])
		self.assertEqual(escritas, [])  # a linha em foco nao e reescrita: o NVDA falaria duas vezes
		sim.falas.clear()
		for _i in range(4):
			tecla(wx.WXK_UP, True)
		self.assertEqual(l.GetFocusedItem(), 3)
		self.assertEqual(l.GetItemText(3), "média de 50 dias, mostrada, posição 4 de 15")  # o NVDA le ao chegar
		self.assertEqual(sim.falas, [])
		l.Focus(5)
		self.esperar(0.8)
		self.assertEqual([l.GetItemText(i) for i in range(15) if i != 5], [l.texto(i) for i in range(15) if i != 5])
		self.assertEqual(l.GetItemText(3), "média de 50 dias, mostrada")
		l.Focus(14)
		self.esperar(0.1)
		tecla(wx.WXK_SPACE)
		self.assertIn("não podem ser escondidos", sim.falas[-1])
		tecla(wx.WXK_DOWN, True)
		self.assertIn("última posição", sim.falas[-1])
		l.Focus(1)
		self.esperar(0.1)
		tecla(wx.WXK_UP, True)
		self.assertIn("primeira posição", sim.falas[-1])
		escolhidas = l.informacoes
		self.assertEqual(escolhidas[3], ["media50", True])
		d._restaurar(None)
		from marketToolsLib import informacoes as inf
		self.assertEqual(l.informacoes, inf.padrao())
		self.assertEqual(l.GetItemText(3), "em 30 dias, escondida")
		d.Destroy()
		# Pelas Preferencias: so vale ao confirmar, e a lista volta para a linha curta.
		j.l_criptos.campo = j.l_favoritos.campo = "var7"
		painel = self.dialogo.categoryClasses[0](self.quadro)

		def modal(d):
			d.lista.informacoes = [[c, c in ("curta", "fonte", "media50")] for c, _v in escolhidas]
			return wx.ID_OK
		with mock.patch("wx.Dialog.ShowModal", modal):
			painel._escolher_informacoes()
		self.assertEqual(j.s.dados.informacoes, inf.padrao())
		painel.onSave()
		self.esperar(0.5)
		self.assertEqual((j.l_criptos.campo, j.l_favoritos.campo), ("curta", "curta"))
		self.assertEqual([c for c, _r, _v in j.l_criptos.linhas[0].campos()], ["curta", "media50", "fonte"])

	def test_control_c_na_lista(self):
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		foco = j.l_criptos.GetFocusedItem()
		self.tecla(ord("C"), ctrl=True)
		self.esperar()
		linhas = sim.copiados[0].splitlines()
		self.assertTrue(linhas[0].startswith("Bitcoin, 40.850 euros"), linhas)
		self.assertTrue(linhas[-1].startswith("fonte: "))
		self.assertEqual((len(linhas), sim.falas[-1]), (8, "Copiado"))
		self.assertEqual(j.l_criptos.GetFocusedItem(), foco)
		# Em outro controle, Control+C continua sendo do Windows.
		e = self.tecla(ord("C"), foco=j.c_busca, ctrl=True)
		self.assertTrue(e.GetSkipped())
		self.assertEqual(len(sim.copiados), 1)

	def test_alerta_por_porcentagem(self):
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		rotulos = []

		def modal(d):
			rotulos.append(d._rotulo_valor.GetLabel())
			d.c_tipo.SetSelection(1)
			d._rotular_valor()
			rotulos.append(d._rotulo_valor.GetLabel())
			d.c_sentido.SetSelection(1)
			for texto in ("0", "100", "-5", "10%"):
				d.c_valor.SetValue(texto)
				with mock.patch.object(d, "EndModal", rotulos.append):
					d._ok(None)
			return wx.ID_OK
		with mock.patch("wx.Dialog.ShowModal", modal):
			j.executar("alerta", j.l_criptos.linhas[0], "curta", "")
			self.esperar(0.8)
		self.assertEqual(rotulos, ["&Valor, em euros:", "&Porcentagem a partir do preço atual:", wx.ID_OK])
		self.assertEqual(sim.falas[-1], "Alerta criado: Bitcoin, cair 10% desde 40.850 euros, alvo 36.765 euros")
		self.assertEqual(len([f for f in sim.falas if "maior que zero" in f]), 2)
		vistos = []

		def ver(d):
			vistos.append((d.c_tipo.GetSelection(), d.c_valor.GetValue(), d.c_sentido.GetSelection()))
			return wx.ID_CANCEL
		with mock.patch("wx.Dialog.ShowModal", ver):
			j.executar("editar", j.l_alertas.linhas[0], "curta", "")
			self.esperar(0.5)
		self.assertEqual(vistos, [(1, "10", 1)])

	def test_comparar(self):
		from marketToolsLib import telas
		j = self.abrir()
		j.s.alternar_favorito({"tipo": "cripto", "id": "okb", "sigla": "OKB", "nome": "OKB"})
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		visto = {}

		def modal(d):
			if isinstance(d, telas.EscolherMoedaDialog):
				visto["moedas"] = d.l_moedas.GetStrings()
				d.c_busca.SetValue("zzz")
				visto["vazio"] = d.b_ok.IsEnabled()
				d.c_busca.SetValue("eth")
				visto["filtro"] = d.l_moedas.GetStrings()
				return wx.ID_OK
			wx.CallLater(1500, self.app.ExitMainLoop)
			laco = wx.GUIEventLoop()
			wx.CallLater(1500, laco.Exit)
			laco.Run()
			visto["titulo"] = d.GetTitle()
			botao = next(c for c in d.GetChildren() if isinstance(c, wx.Button) and c.GetId() != wx.ID_CANCEL)
			botao.ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, botao.GetId()))
			visto["linhas"] = [d.lista.GetItemText(i) for i in range(d.lista.GetItemCount())]
			return wx.ID_CANCEL
		with mock.patch("wx.Dialog.ShowModal", modal):
			j.executar("comparar", j.l_criptos.linhas[0], "curta", "")
		self.esperar(0.3)
		self.assertEqual(visto["moedas"][0], "OKB, OKB, favorito")
		self.assertNotIn("Bitcoin, BTC", visto["moedas"])
		self.assertFalse(visto["vazio"])
		self.assertEqual((visto["filtro"], visto["titulo"]), (["Ethereum, ETH"], "Bitcoin e Ethereum"))
		self.assertEqual(sim.copiados[0].splitlines()[0], visto["linhas"][0])
		self.assertEqual(len(sim.copiados[0].splitlines()), len(visto["linhas"]))
		self.assertEqual(visto["linhas"][0], "preço: Bitcoin 40.850 euros, Ethereum 1.260,77 euros")
		self.assertTrue(any(t.startswith("em 30 dias: Bitcoin caiu") for t in visto["linhas"]), visto["linhas"])
		self.assertEqual((j._comparacao, j.s.periodos.comparando, j._ocupada), (None, [], False))

	def test_historico_com_periodos(self):
		from marketToolsLib import linhas, periodos as per, telas
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		contagens = []

		def modal(d):
			contagens.append((d.GetTitle(), d.c_periodo.GetStrings(), d.lista.GetItemCount()))
			d.lista.Focus(2)
			e = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
			e.SetKeyCode(ord("C"))
			e.SetControlDown(True)
			self.assertTrue(d.lista.tecla(e))
			# A Kraken autorizou o CSV, mas nao a copia do periodo inteiro para a area de transferencia.
			self.assertEqual([c.GetLabel() for c in d.GetChildren() if isinstance(c, wx.Button)],
				["&Exportar como CSV...", "&Fechar"])
			caminho = os.path.join(self.pasta.name, "saida.csv")
			with mock.patch("wx.FileDialog.ShowModal", lambda f: wx.ID_OK), \
				mock.patch("wx.FileDialog.GetPath", lambda f: caminho):
				d._exportar()
			with open(caminho, encoding="utf-8-sig") as f:
				self.assertTrue(f.readline().startswith("Data;Abertura;"))
			for n in (1, 2, 3):
				d.c_periodo.SetSelection(n)
				d._trocar()
				laco = wx.GUIEventLoop()
				wx.CallLater(700, laco.Exit)
				laco.Run()
				contagens.append(d.lista.GetItemCount())
				contagens.append(d.lista.GetItemText(0)[:20])
			return wx.ID_CANCEL
		with mock.patch("wx.Dialog.ShowModal", modal):
			j.executar("historico", j.l_criptos.linhas[0], "curta", "")
			wx.CallLater(4000, self.app.ExitMainLoop)
			self.esperar(4)
		self.assertEqual(contagens[0], ("Histórico: Bitcoin", [linhas.NOMES_DOS_PERIODOS[p] for p in per.PERIODOS], 8))
		self.assertIn(contagens[1], (30, 31))
		self.assertIn(contagens[3], (14, 15))
		self.assertIn(contagens[5], (13, 14))
		self.assertEqual(contagens[2::2], ["Resumo: em 30 dias, ", "Resumo: em 90 dias, ", "Resumo: em 1 ano, Bi"])
		self.assertEqual(len(sim.copiados), 1)
		dia = sim.copiados[0].splitlines()
		self.assertEqual([t.split(":")[0] for t in dia[1:]],
			["abertura", "máxima", "mínima", "volume na Kraken"])
		self.assertIn("fechou em", dia[0])
		self.assertTrue(telas)

	def test_conversor(self):
		j = self.abrir()
		for _i in range(2):
			self.tecla(wx.WXK_TAB, ctrl=True, shift=True)
		self.esperar()
		self.assertEqual(j._aba(), "moedas")
		self.assertEqual(j.l_moedas.GetItemCount(), 11)
		j.c_valor.SetValue("100")
		self.tecla(wx.WXK_RETURN, j.c_valor)
		self.assertTrue(j.c_resultado.GetValue().startswith("100,00 dólares: 93,78 euros"), j.c_resultado.GetValue())
		j.c_valor.SetValue("abc")
		j._converter()
		self.assertIn("Digite um número", sim.falas[-1])

	def test_sem_internet(self):
		self.net.cair = {"http": "conexao"}
		j = self.abrir()
		self.tecla(wx.WXK_TAB, ctrl=True)
		self.esperar()
		self.assertIn("Sem conexão com a CoinGecko", j.l_criptos.GetItemText(0))
		self.tecla(wx.WXK_F5)
		self.esperar()
		self.assertIn("Sem conexão", sim.falas[-1])
		self.net.cair = {}
		self.tecla(wx.WXK_F5)
		self.esperar()
		self.assertEqual(sim.falas[-1], "Atualizado")
		self.assertEqual(j.l_criptos.GetItemCount(), 6)

	def test_preferencias_com_a_janela_aberta(self):
		j = self.abrir()
		classe = self.dialogo.categoryClasses[0]
		p = classe(self.quadro)
		p._moeda.SetSelection(1)
		p._chave.SetValue(" abc ")
		self.assertFalse(p._falar.GetValue())
		self.assertEqual(p._minima.GetStringSelection(), "0,5%")
		p._falar.SetValue(True)
		p._minima.SetSelection(3)
		self.assertFalse(p._som.GetValue())
		p._som.SetValue(True)
		p.onSave()
		self.esperar()
		from marketToolsLib import dados
		d = dados.Dados(j.s.dados.caminho)
		self.assertEqual((d.falar_foco, str(d.minima), d.som), (True, "1", True))
		self.assertEqual((j.s.moeda, j.s.gecko.chave), ("USD", "abc"))
		self.assertIn("dólares", j.l_criptos.GetItemText(0))
		self.assertNotIn("USD", [l.item["id"] for l in j.l_moedas.linhas])

	def test_tela_segura(self):
		import globalVars
		globalVars.appArgs.secure = True
		self.plugin = self.mod.GlobalPlugin()
		self.plugin._abrir()
		self.plugin._falar_favoritos()
		self.assertEqual((self.plugin._janela, sim.falas, self.dialogo.categoryClasses), (None, [], []))

	def test_fechar_com_consulta_em_andamento(self):
		lenta = self.net
		with mock.patch("marketToolsLib.rede.baixar_json", lambda *a: (time.sleep(0.3), lenta(*a))[1]):
			j = self.abrir()
			j.s.historico({"tipo": "cripto", "id": "bitcoin", "sigla": "BTC", "nome": "Bitcoin"}, 7, lambda *a: None)
			j.Close()
			self.esperar(1)
		self.assertFalse(self.plugin._janela)

	def test_atalhos(self):
		self.assertEqual([self.mod.GlobalPlugin.script_abrir.gesto, self.mod.GlobalPlugin.script_falarFavoritos.gesto],
			["kb:NVDA+alt+p", "kb:NVDA+alt+f"])


if __name__ == "__main__":
	unittest.main()
