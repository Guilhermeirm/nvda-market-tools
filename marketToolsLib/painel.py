# -*- coding: utf-8 -*-
# Categoria "Market Tools" em Preferencias > Configuracoes do NVDA.

import addonHandler
addonHandler.initTranslation()

import wx
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import SettingsPanel

from . import moedas
from . import numeros as num
from . import telas
from .dados import INTERVALO_MAX, INTERVALO_MIN, MINIMAS


class MarketToolsPanel(SettingsPanel):
	title = "Market Tools"
	servico = None  # preenchido pelo GlobalPlugin

	def makeSettings(self, settingsSizer):
		d = self.servico.dados
		h = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		self._moeda = h.addLabeledControl(_("&Default currency for prices:"), wx.Choice,
			choices=[moedas.NOMES[m] for m in moedas.MOEDAS_PADRAO])
		self._moeda.SetSelection(moedas.MOEDAS_PADRAO.index(d.moeda) if d.moeda else 0)
		self._intervalo = h.addLabeledControl(
			_("&Update Kraken prices and check alerts every how many seconds:"),
			nvdaControls.SelectOnFocusSpinCtrl, min=INTERVALO_MIN, max=INTERVALO_MAX, initial=d.intervalo)
		self._falar = h.addItem(wx.CheckBox(self, label=_("&Speak when the focused coin changes")))
		self._falar.SetValue(d.falar_foco)
		self._minima = h.addLabeledControl(_("Minimum &change to speak:"), wx.Choice,
			choices=[num.numero(m, 1) + "%" for m in MINIMAS])
		self._minima.SetSelection(MINIMAS.index(d.minima))
		self._som = h.addItem(wx.CheckBox(self, label=_("&Play a short sound when an alert goes off")))
		self._som.SetValue(d.som)
		self._informacoes = [list(i) for i in d.informacoes]
		self._b_informacoes = h.addItem(wx.Button(self, label=_("&Information in the lists...")))
		self._b_informacoes.Bind(wx.EVT_BUTTON, lambda e: self._escolher_informacoes())
		# Campo de senha: assim nem a voz nem o registro do NVDA repetem a chave.
		self._chave = h.addLabeledControl(
			_("CoinGecko free &key, optional (paste it with Control+V instead of typing):"),
			wx.TextCtrl, style=wx.TE_PASSWORD)
		self._chave.SetValue(d.chave)

	def _escolher_informacoes(self):
		"""Vale so ao confirmar as Configuracoes do NVDA, como as outras opcoes."""
		d = telas.InformacoesDialog(self, self._informacoes)
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				self._informacoes = d.lista.informacoes
		finally:
			d.Destroy()
		self._b_informacoes.SetFocus()

	def onSave(self):
		self.servico.preferencias(moedas.MOEDAS_PADRAO[self._moeda.GetSelection()], self._intervalo.GetValue(),
			self._chave.GetValue().strip(), self._falar.GetValue(), MINIMAS[self._minima.GetSelection()],
			self._som.GetValue(), self._informacoes)
