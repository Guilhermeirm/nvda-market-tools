# -*- coding: utf-8 -*-
# Market Tools para NVDA: ponto de entrada. O resto fica em marketToolsLib, na raiz do
# complemento. Este precisa ser o unico arquivo em globalPlugins, sem __init__.py.

import os
import sys

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _RAIZ not in sys.path:
	sys.path.insert(0, _RAIZ)

import addonHandler
addonHandler.initTranslation()

import globalPluginHandler
import globalVars
import gui
import tones
import ui
import wx
from gui.settingsDialogs import NVDASettingsDialog
from scriptHandler import script

from marketToolsLib import linhas, telas
from marketToolsLib.dados import Dados
from marketToolsLib.painel import MarketToolsPanel
from marketToolsLib.servico import Servico

# Quanto esperar pela internet antes de falar os favoritos com o que houver.
ESPERA_MAXIMA = 8000
# De quanto em quanto tempo ver se ja e hora de consultar os alertas, em milissegundos.
PASSO_DOS_ALERTAS = 5000


def _pode_gravar():
	try:
		import NVDAState
		return NVDAState.shouldWriteToDisk()
	except (ImportError, AttributeError):
		return not globalVars.appArgs.secure


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = "Market Tools"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._servico = self._janela = self._item = self._relogio = None
		self._abrindo, self._falando = False, None
		if globalVars.appArgs.secure:  # telas seguras do Windows
			return
		self._servico = Servico(
			Dados(os.path.join(globalVars.appArgs.configPath, "marketTools", "dados.json"), _pode_gravar),
			wx.CallAfter, ui.message)
		self._servico.tocar = lambda: tones.beep(880, 120)
		# Verifica os alertas mesmo com a janela fechada. So anda quando ha algum ligado.
		self._relogio = wx.PyTimer(self._servico.tique_alertas)
		self._servico.alertas.ao_ligar = self._ajustar_relogio
		self._ajustar_relogio()
		MarketToolsPanel.servico = self._servico
		NVDASettingsDialog.categoryClasses.append(MarketToolsPanel)
		self._menu = gui.mainFrame.sysTrayIcon.toolsMenu
		# Translators: item in the NVDA Tools menu
		self._item = self._menu.Append(wx.ID_ANY, _("Market Tools..."))
		gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, lambda e: wx.CallAfter(self._abrir), self._item)

	def terminate(self):
		if self._servico:
			self._servico.alertas.ao_ligar = lambda: None
			self._relogio.Stop()
			if self._janela:
				self._janela.Close(True)
			self._servico.encerrar()
			if MarketToolsPanel in NVDASettingsDialog.categoryClasses:
				NVDASettingsDialog.categoryClasses.remove(MarketToolsPanel)
			try:
				self._menu.Remove(self._item)
			except Exception:  # o NVDA pode ja ter desfeito o menu
				pass
		super().terminate()

	def _ajustar_relogio(self):
		if not self._servico.alertas.ligados():
			self._relogio.Stop()
		elif not self._relogio.IsRunning():
			self._relogio.Start(PASSO_DOS_ALERTAS)

	def _abrir(self):
		if not self._servico or self._servico.encerrado or self._abrindo:
			return
		if self._janela:
			self._janela.Raise()
			return
		self._abrindo = True
		gui.mainFrame.prePopup()
		try:
			if not self._servico.moeda:
				moeda = telas.escolher_moeda_padrao(gui.mainFrame)
				if not moeda:
					return
				d = self._servico.dados
				self._servico.preferencias(moeda, d.intervalo, d.chave)
			self._janela = telas.Janela(gui.mainFrame, self._servico)
			self._janela.CentreOnScreen()
			self._janela.Show()
			self._janela.lista_atual().SetFocus()
		finally:
			gui.mainFrame.postPopup()
			self._abrindo = False

	@script(
		# Translators: command description in the NVDA Input Gestures dialog
		description=_("Opens Market Tools"),
		gesture="kb:NVDA+alt+p",
	)
	def script_abrir(self, gesture):
		wx.CallAfter(self._abrir)

	@script(
		# Translators: command description in the NVDA Input Gestures dialog
		description=_("Speaks the Market Tools favorites without opening anything"),
		gesture="kb:NVDA+alt+f",
	)
	def script_falarFavoritos(self, gesture):
		wx.CallAfter(self._falar_favoritos)

	# Sem tecla padrao: quem quiser escolhe uma em Definir comandos.
	@script(
		# Translators: command description in the NVDA Input Gestures dialog
		description=_("Speaks the active Market Tools alerts"),
	)
	def script_falarAlertas(self, gesture):
		if self._servico and not self._servico.encerrado:
			wx.CallAfter(ui.message, linhas.fala_dos_alertas(self._servico))

	def _falar_favoritos(self):
		s = self._servico
		if not s or s.encerrado or self._falando:
			return
		if not s.moeda:
			ui.message(_("Open Market Tools once to choose the default currency."))
			return
		# Cada pedido tem o seu marcador: o limite de espera de um nao pode falar por outro.
		self._falando = pedido = object()

		def falar(erro=None):
			if self._falando is pedido and not s.encerrado:
				self._falando = None
				ui.message(linhas.fala_dos_favoritos(s, erro))
		if s.preparar_favoritos(falar):
			ui.message(_("Checking"))
			wx.CallLater(ESPERA_MAXIMA, falar)
