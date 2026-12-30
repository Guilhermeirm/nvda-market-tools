# -*- coding: utf-8 -*-
# Janelas do Market Tools. Tudo aqui roda na thread principal.

import addonHandler
addonHandler.initTranslation()

import os
import unicodedata
from decimal import Decimal

import api
import ui
import wx

from . import alertas as ale
from . import calculos as calc
from . import exportar as exp
from . import fontes as fon
from . import informacoes as inf
from . import linhas as lin
from . import moedas
from . import numeros as num
from . import periodos as per
from . import textos
from .servico import NAO_CALCULADO, mensagem_de_erro

_ESQUERDA = (wx.WXK_LEFT, wx.WXK_NUMPAD_LEFT)
_DIREITA = (wx.WXK_RIGHT, wx.WXK_NUMPAD_RIGHT)
# Quanto esperar para reescrever uma linha que acabou de sair de foco, em milissegundos.
ESPERA_LINHA = 500
_ENTER = (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)


def falar_depois(texto):
	"""Fala um pouco depois, para o NVDA nao cortar ao ler o foco que volta."""
	wx.CallLater(300, ui.message, texto)


def copiar(texto):
	falar_depois(_("Copied") if api.copyToClip(texto) else _("Could not copy"))


def sem_acentos(texto):
	return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c))


class ListaLateral(wx.ListCtrl):
	"""Lista de uma linha por item, com informacoes extras para a direita.

	Cada linha guarda o texto da informacao atual. Assim, ao trocar de moeda, o
	proprio NVDA le a linha nova, com voz e braille. A linha em foco nunca e
	reescrita enquanto esta em foco, para o NVDA nao repetir a leitura. A que acabou de
	sair de foco tambem espera um pouco: o NVDA pode ainda achar que ela esta em foco, e
	leria a mudanca de texto antes da linha nova.
	Ha so uma coluna de proposito: com varias, o NVDA leria todas a cada linha.
	wx.ListCtrl, e nao wx.ListBox: trocar o texto nao apaga nem recria a linha.

	A informacao atual e guardada pelo codigo, e nao pelo numero: uma moeda comum e uma
	criptomoeda tem informacoes diferentes e podem estar juntas nos favoritos.

	`minima` devolve a variacao, em %, a partir da qual o preco novo da linha em foco e
	falado sozinho, ou None para ficar em silencio, que e o normal."""

	def __init__(self, pai, linhas, altura=260, minima=lambda: None):
		super().__init__(pai, style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER)
		self.linhas = []
		self.campo = "curta"
		self._na_tela = []
		self._montando = False
		self._atual = -1        # ultima linha que teve o foco
		self._deixadas = set()  # sairam de foco ha pouco: ninguem as reescreve ainda
		self._parada = False
		self._relogio = wx.Timer(self)
		self._esperando = None  # linha em foco que ainda estava sem preco
		self._minima = minima
		self._ouvido = None     # (chave, valor, fonte) do ultimo preco que a pessoa ouviu
		self.InsertColumn(0, "", width=640)
		self.SetMinSize((680, altura))
		self.definir(linhas)
		self.Bind(wx.EVT_TIMER, self._fim_da_espera, self._relogio)
		self.Bind(wx.EVT_WINDOW_DESTROY, self._destruida)
		self.Bind(wx.EVT_LIST_ITEM_FOCUSED, self._trocou)
		self.Bind(wx.EVT_KILL_FOCUS, self._perdeu_foco)
		self.Bind(wx.EVT_SET_FOCUS, self._ganhou_foco)

	def definir(self, linhas):
		"""Troca todas as linhas. Se forem as mesmas, so atualiza os textos."""
		if self.linhas and [l.chave for l in linhas] == [l.chave for l in self.linhas] and (
				linhas[0].chave != "texto" or linhas[0].nome == self.linhas[0].nome):
			self.linhas = linhas
			self.atualizar()
			return
		atual = self.linha()
		antes = max(self.GetFocusedItem(), 0)
		self._montando = True
		self._relogio.Stop()
		self._deixadas.clear()  # os numeros das linhas mudam
		self._atual = -1
		try:
			self.DeleteAllItems()
			self.linhas = linhas
			self._na_tela = [self.texto(i) for i in range(len(linhas))]
			for i, t in enumerate(self._na_tela):
				self.InsertItem(i, t)
			if linhas:
				chaves = [l.chave for l in linhas]
				seguinte = atual and next((l.chave for l in linhas if getattr(l, "chave_antiga", 0) == atual.chave), None)
				i = chaves.index(atual.chave) if atual and atual.chave in chaves else (
					chaves.index(seguinte) if seguinte else min(antes, len(linhas) - 1) if atual and atual.chave != "texto" else 0)
				self.Focus(i)
				self.Select(i)
				self._atual = i
				self._esperando = linhas[i].chave if linhas[i].pendente else None
				self._ouviu(linhas[i])
		finally:
			self._montando = False

	def linha(self):
		i = self.GetFocusedItem()
		return self.linhas[i] if 0 <= i < len(self.linhas) else None

	def _indice(self, campos):
		return next((n for n, c in enumerate(campos) if c[0] == self.campo), 0)

	def _campo(self, i):
		campos = self.linhas[i].campos()
		return campos[self._indice(campos)]

	def texto(self, i):
		_codigo, rotulo, valor = self._campo(i)
		nome = self.linhas[i].nome
		if rotulo:
			return "%s, %s: %s" % (nome, rotulo, valor)
		return lin.texto_inicial(self.linhas[i], valor)

	def atualizar(self):
		"""Reescreve em silencio as linhas que mudaram, menos a que esta em foco."""
		foco = self.GetFocusedItem() if self.HasFocus() else None
		self._reescrever(foco)
		# A pessoa ouviu "consultando" e ficou parada ali: diz o preco quando ele chega.
		if foco is not None and self._esperando is not None:
			l = self.linha()
			if l is None or l.chave != self._esperando:
				self._esperando = None
			elif not l.pendente:
				self._esperando = None
				self._ouviu(l)
				ui.message(self.texto(foco))
		if foco is not None:
			self._falar_se_mudou()

	def _ouviu(self, linha):
		p = linha.preco()
		self._ouvido = p and (linha.chave,) + tuple(p)

	def _falar_se_mudou(self):
		"""Opcao das Preferencias: fala o preco novo da linha em foco."""
		minima, l = self._minima(), self.linha()
		p = l.preco() if l else None
		if not p:
			return
		if not self._ouvido or (self._ouvido[0], self._ouvido[2]) != (l.chave, p[1]):
			# Outra fonte, outro preco: a diferenca entre as duas nao e uma mudanca do mercado.
			# Vale tambem com a opcao desligada, para a comparacao estar certa ao liga-la.
			self._ouviu(l)
		elif minima is not None and abs(calc.variacao(p[0], self._ouvido[1])) >= minima:
			self._ouviu(l)
			# Prioridade normal: entra na fila depois do que o NVDA estiver falando.
			ui.message(lin.texto_inicial(l))

	def _reescrever(self, manter):
		for i in range(len(self.linhas)):
			if i == manter or i in self._deixadas:
				continue
			novo = self.texto(i)
			if self._na_tela[i] != novo:
				self._na_tela[i] = novo
				self.SetItemText(i, novo)

	def _trocou(self, evento):
		# A linha que acabou de sair de foco pode estar com texto antigo: e corrigida depois.
		# Ao fechar a janela, o Windows ainda manda avisos de itens sendo apagados.
		i = evento.GetIndex()
		if self and not self._montando and not self.IsBeingDeleted() and 0 <= i < len(self.linhas):
			if self._atual != i:
				self._deixar(self._atual)
				self._atual = i
			self._esperando = self.linhas[i].chave if self.linhas[i].pendente else None
			self._ouviu(self.linhas[i])
		evento.Skip()

	def _ganhou_foco(self, evento):
		l = self.linha()
		if l and not self._montando:
			self._ouviu(l)
		evento.Skip()

	def _perdeu_foco(self, evento):
		if self and not self._montando:
			self._deixar(self.GetFocusedItem())
		evento.Skip()

	def _deixar(self, i):
		"""A linha saiu de foco: espera, contando de novo a cada troca."""
		if self._parada or self.IsBeingDeleted():
			return
		if 0 <= i < len(self.linhas):
			self._deixadas.add(i)
		self._relogio.StartOnce(ESPERA_LINHA)

	def _fim_da_espera(self, evento):
		if not self or self._parada or self.IsBeingDeleted():
			return
		self._deixadas.clear()
		self._reescrever(self.GetFocusedItem() if self.HasFocus() else None)

	def parar(self):
		"""A janela vai fechar: nada mais e reescrito."""
		self._parada = True
		self._relogio.Stop()

	def _destruida(self, evento):
		if evento.GetWindow() is self:
			self.parar()
		evento.Skip()

	def mover(self, passo):
		i = self.GetFocusedItem()
		if not 0 <= i < len(self.linhas):
			return
		campos = self.linhas[i].campos()
		destino = self._indice(campos) + passo
		if 0 <= destino < len(campos):
			self.campo = campos[destino][0]
			self._reescrever(i)
		codigo, rotulo, valor = self._campo(i)
		if codigo == "curta":
			self._ouviu(self.linhas[i])
		# No comeco, a linha completa; nas outras, so a informacao.
		ui.message("%s: %s" % (rotulo, valor) if rotulo else self.texto(i))

	def falar_agora(self):
		"""Barra de espaco: o valor deste momento, sem mover o foco nem mexer na linha."""
		l = self.linha()
		if l is None:
			return
		if not l.pendente:
			self._esperando = None
		self._ouviu(l)
		ui.message(l.falar_agora(self.campo))

	def tecla(self, evento):
		"""Setas laterais, espaco e Control+C. Devolve True se a tecla foi usada."""
		kc = evento.GetKeyCode()
		if kc == ord("C") and evento.ControlDown() and not evento.AltDown() and not evento.ShiftDown():
			if self.linha():
				copiar(lin.texto_completo(self.linha()))
			return True
		if evento.HasAnyModifiers() or evento.ShiftDown():
			return False
		if kc == wx.WXK_SPACE:
			self.falar_agora()
			return True
		if kc not in _ESQUERDA + _DIREITA:
			return False
		self.mover(1 if kc in _DIREITA else -1)
		return True


class LinhaDesenhada(wx.Window):
	"""Texto visivel que o NVDA nao fala ao abrir a janela.

	O NVDA junta os textos comuns (wx.StaticText) de uma caixa de dialogo e os le na
	abertura. Uma janela que desenha o proprio texto e so um painel para ele. Tambem nao
	recebe foco: quem usa o teclado le os creditos no botao Fontes e avisos."""

	def __init__(self, pai, texto):
		super().__init__(pai, style=wx.BORDER_NONE)
		self._texto = texto
		self.SetCanFocus(False)
		# Os termos da CoinGecko pedem letra de pelo menos 10 pontos no credito.
		letra = self.GetFont()
		letra.SetPointSize(max(10, letra.GetPointSize()))
		self.SetFont(letra)
		self.SetMinSize(self.GetTextExtent(texto) + wx.Size(4, 4))
		self.Bind(wx.EVT_PAINT, self._pintar)

	def AcceptsFocus(self):
		return False

	def AcceptsFocusFromKeyboard(self):
		return False

	def _pintar(self, evento):
		dc = wx.PaintDC(self)
		dc.SetFont(self.GetFont())
		dc.SetTextForeground(self.GetParent().GetForegroundColour())
		dc.DrawText(self._texto, 2, 2)


class TextoDialog(wx.Dialog):
	"""Texto para ler linha a linha com as setas. Escape fecha."""

	def __init__(self, pai, titulo, texto):
		super().__init__(pai, title=titulo, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		caixa = wx.BoxSizer(wx.VERTICAL)
		self._texto = wx.TextCtrl(self, value=texto, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
		self._texto.SetMinSize((600, 320))
		self._texto.SetInsertionPoint(0)
		caixa.Add(self._texto, 1, wx.EXPAND | wx.ALL, 8)
		fechar = wx.Button(self, wx.ID_CANCEL, _("&Close"))
		caixa.Add(fechar, 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
		self.SetSizerAndFit(caixa)
		self.SetEscapeId(wx.ID_CANCEL)
		self._texto.SetFocus()


class ListaDeInformacoes(ListaLateral):
	"""Quais informacoes aparecem nas listas, e em que ordem. Espaco mostra ou esconde; Alt com
	as setas muda de lugar. Segue as regras da ListaLateral: a linha em foco nao e reescrita,
	para o NVDA nao falar duas vezes."""

	def __init__(self, pai, informacoes):
		self.informacoes = [list(i) for i in informacoes]
		super().__init__(pai, self._linhas(), altura=330)

	def _linhas(self):
		linhas = []
		for codigo, visivel in self.informacoes:
			l = lin.LinhaTexto(self._estado(codigo, visivel))
			l.chave = codigo
			linhas.append(l)
		return linhas

	@staticmethod
	def _estado(codigo, visivel):
		# Translators: state of an information in the list settings. Example: "50-day average, shown"
		return (_("{informacao}, shown") if visivel else _("{informacao}, hidden")).format(informacao=inf.NOMES[codigo])

	def _frase(self, i):
		# Translators: spoken after a change. Example: "50-day average, shown, position 4 of 15"
		return _("{estado}, position {n} of {total}").format(estado=self._estado(*self.informacoes[i]), n=i + 1,
			total=len(self.informacoes))

	def mover(self, passo):
		pass  # aqui nao ha informacoes para os lados

	def falar_agora(self):
		"""Espaco: mostra ou esconde."""
		i = self.GetFocusedItem()
		if not 0 <= i < len(self.informacoes):
			return
		codigo, visivel = self.informacoes[i]
		if codigo == inf.PRIMEIRA:
			ui.message(_("Name, price and 24 hours always come first and cannot be hidden."))
		elif codigo == inf.FONTE:
			ui.message(_("The source and time cannot be hidden. You can change their position."))
		else:
			self.informacoes[i][1] = not visivel
			self.linhas = self._linhas()
			ui.message(self._frase(i))

	def mudar_de_lugar(self, passo):
		i = self.GetFocusedItem()
		destino = i + passo
		if not 0 <= i < len(self.informacoes):
			return
		if self.informacoes[i][0] == inf.PRIMEIRA or destino == 0:
			ui.message(_("Name, price and 24 hours always come first and cannot be hidden.") if i == 0 else
				_("It is already in the first position available."))
			return
		if destino >= len(self.informacoes):
			ui.message(_("It is already in the last position."))
			return
		self.informacoes.insert(destino, self.informacoes.pop(i))
		self.linhas = self._linhas()
		# A linha de destino recebe a frase inteira ANTES do foco: o NVDA a le uma vez, ao chegar.
		self._deixadas.discard(destino)
		self._na_tela[destino] = self._frase(destino)
		self.SetItemText(destino, self._na_tela[destino])
		self.Focus(destino)
		self.Select(destino)

	def restaurar(self):
		self.informacoes = inf.padrao()
		self.linhas = []
		self.definir(self._linhas())

	def tecla(self, evento):
		kc = evento.GetKeyCode()
		if evento.AltDown() and not evento.ControlDown() and kc in (wx.WXK_UP, wx.WXK_DOWN, wx.WXK_NUMPAD_UP, wx.WXK_NUMPAD_DOWN):
			self.mudar_de_lugar(-1 if kc in (wx.WXK_UP, wx.WXK_NUMPAD_UP) else 1)
			return True
		return super().tecla(evento)


class _DialogoComLista(wx.Dialog):
	"""Base das janelas com uma ListaLateral: Escape fecha, e as setas e o espaco vao para ela."""
	lista = None

	def __init__(self, pai, titulo):
		super().__init__(pai, title=titulo, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.SetEscapeId(wx.ID_CANCEL)
		self.Bind(wx.EVT_CHAR_HOOK, self._tecla)

	def Destroy(self):
		if self.lista:
			self.lista.parar()
		return super().Destroy()

	def _tecla(self, evento):
		if not (self.FindFocus() is self.lista and self.lista.tecla(evento)):
			evento.Skip()

	def _rotulado(self, caixa, rotulo, controle, proporcao=0):
		caixa.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.TOP, 8)
		c = controle()
		caixa.Add(c, proporcao, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
		return c


class InformacoesDialog(_DialogoComLista):
	def __init__(self, pai, informacoes):
		super().__init__(pai, _("Information in the lists"))
		caixa = wx.BoxSizer(wx.VERTICAL)
		self.lista = self._rotulado(caixa, _("Space shows or hides. Alt+up arrow and Alt+down arrow change the order."),
			lambda: ListaDeInformacoes(self, informacoes), 1)
		botoes = wx.BoxSizer(wx.HORIZONTAL)
		self.b_restaurar = wx.Button(self, label=_("&Restore defaults"))
		self.b_restaurar.Bind(wx.EVT_BUTTON, self._restaurar)
		ok = wx.Button(self, wx.ID_OK, _("OK"))
		ok.SetDefault()
		for b in (self.b_restaurar, ok, wx.Button(self, wx.ID_CANCEL, _("Cancel"))):
			botoes.Add(b, 0, wx.RIGHT, 8)
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
		self.SetSizerAndFit(caixa)
		self.lista.SetFocus()

	def _restaurar(self, evento):
		self.lista.restaurar()
		ui.message(_("Defaults restored"))


class HistoricoDialog(_DialogoComLista):
	"""Resumo na primeira linha e depois uma linha por dia, semana ou mes."""

	def __init__(self, pai, servico, item, nome, historico, moeda):
		# Translators: title of the history window
		super().__init__(pai, _("History: {nome}").format(nome=nome))
		self._s, self._item, self._nome, self._moeda, self._pedido = servico, item, nome, moeda, None
		self._h = historico  # o que esta na lista agora, ou None
		caixa = wx.BoxSizer(wx.VERTICAL)
		self.c_periodo = self._rotulado(caixa, _("&Period:"), lambda: wx.Choice(self,
			choices=[lin.NOMES_DOS_PERIODOS[p] for p in per.PERIODOS]))
		self.c_periodo.SetSelection(per.PERIODOS.index(historico["periodo"]))
		self.c_periodo.Bind(wx.EVT_CHOICE, lambda e: self._trocar())
		self.lista = self._rotulado(caixa, _("History"), lambda: ListaLateral(self, self._linhas(historico)), 1)
		# Sem "Copiar tudo": a Kraken autorizou salvar em CSV, mas nao falou da area de
		# transferencia. Control+C copia uma linha.
		botoes = wx.BoxSizer(wx.HORIZONTAL)
		self.b_exportar = wx.Button(self, label=_("&Export as CSV..."))
		self.b_exportar.Bind(wx.EVT_BUTTON, lambda e: self._exportar())
		botoes.Add(self.b_exportar, 0, wx.RIGHT, 8)
		botoes.Add(wx.Button(self, wx.ID_CANCEL, _("&Close")))
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
		self.SetSizerAndFit(caixa)
		self.lista.SetFocus()

	def _linhas(self, h):
		return [lin.LinhaTexto(lin.resumo_do_historico(self._nome, h, self._moeda))] + [
			lin.LinhaDia(d, self._moeda, h) for d in h["dias"]]

	def _trocar(self):
		"""Outro periodo. Enquanto a resposta nao vem, a lista antiga nao pode passar por ela."""
		periodo = per.PERIODOS[self.c_periodo.GetSelection()]
		self._h = None  # nem exportar o periodo antigo com o nome do novo
		self._pedido = pedido = object()  # quem desce rapido pelas opcoes so ouve a ultima
		self.lista.definir([lin.LinhaTexto(_("Checking the history"))])

		def fim(h, erro, fonte):
			if not self or self.IsBeingDeleted() or self._pedido is not pedido or self._moeda != self._s.moeda:
				return
			self._h = None if erro else h
			linhas = [lin.LinhaTexto(mensagem_de_erro(fonte, erro))] if erro else self._linhas(h)
			self.lista.campo = "curta"
			self.lista.definir(linhas)
			if not self.lista.HasFocus():
				falar_depois(linhas[0].nome)
		self._s.historico(self._item, periodo, fim)

	def _exportar(self):
		"""Salva o periodo que esta na lista. O botao nunca fica desativado, porque assim sumiria
		do Tab sem explicacao: quando nao da, ele diz por que."""
		h = self._h
		motivo = exp.motivo_para_nao_exportar(h)
		if motivo:
			ui.message(motivo)
			return
		# Translators: title of the window that asks where to save the history
		d = wx.FileDialog(self, _("Export history"), wx.StandardPaths.Get().GetDocumentsDir(),
			exp.nome_do_arquivo(self._item["sigla"], h, self._moeda), "CSV (*.csv)|*.csv",
			wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT)
		try:
			caminho = d.GetPath() if d.ShowModal() == wx.ID_OK else ""
		finally:
			d.Destroy()
		if not caminho:
			return
		try:
			exp.gravar(caminho, exp.texto(self._nome, h, self._moeda))
		except OSError:
			falar_depois(_("Could not save the file. Choose another folder, or close the file if it is open in another program."))
		else:
			falar_depois(_("History saved in {arquivo}").format(arquivo=os.path.basename(caminho)))


class EscolherMoedaDialog(wx.Dialog):
	"""Busca e lista de moedas, com os favoritos marcados. Usada pela comparacao e pela compra
	na carteira de treino."""

	def __init__(self, pai, titulo, itens, favoritos, rotulo_ok=None):
		super().__init__(pai, title=titulo)
		self._todos = [(i, "%s, %s%s" % (moedas.nome_falavel(i["nome"], i["sigla"], i["id"]), i["sigla"],
			", " + _("favorite") if i["id"] in favoritos else "")) for i in itens]
		caixa = wx.BoxSizer(wx.VERTICAL)
		caixa.Add(wx.StaticText(self, label=_("&Search by name or symbol:")), 0, wx.LEFT | wx.TOP, 8)
		self.c_busca = wx.TextCtrl(self)
		caixa.Add(self.c_busca, 0, wx.EXPAND | wx.ALL, 8)
		caixa.Add(wx.StaticText(self, label=_("C&oins:")), 0, wx.LEFT, 8)
		self.l_moedas = wx.ListBox(self, size=(420, 260))
		caixa.Add(self.l_moedas, 1, wx.EXPAND | wx.ALL, 8)
		botoes = wx.StdDialogButtonSizer()
		self.b_ok = wx.Button(self, wx.ID_OK, rotulo_ok or _("&Compare"))
		self.b_ok.SetDefault()
		botoes.AddButton(self.b_ok)
		botoes.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
		botoes.Realize()
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self.c_busca.Bind(wx.EVT_TEXT, lambda e: self._filtrar())
		self.l_moedas.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self.EndModal(wx.ID_OK))
		self._filtrar()
		self.SetSizerAndFit(caixa)
		self.c_busca.SetFocus()

	def _filtrar(self):
		busca = sem_acentos(self.c_busca.GetValue().strip())
		self._vistos = [(i, t) for i, t in self._todos if busca in sem_acentos(t)]
		self.l_moedas.Set([t for _i, t in self._vistos])
		if self._vistos:
			self.l_moedas.SetSelection(0)
		self.b_ok.Enable(bool(self._vistos))

	def escolhida(self):
		n = self.l_moedas.GetSelection()
		return self._vistos[n][0] if 0 <= n < len(self._vistos) else None


class ComparacaoDialog(_DialogoComLista):
	def __init__(self, pai, servico, itens):
		linhas = [lin.LinhaComparacao(servico, itens, c) for c in lin.LinhaComparacao.CODIGOS]
		nomes = [moedas.nome_falavel(i["nome"], i["sigla"], i["id"]) for i in itens]
		# Translators: title of the comparison window
		super().__init__(pai, _("{a} and {b}").format(a=nomes[0], b=nomes[1]))
		caixa = wx.BoxSizer(wx.VERTICAL)
		self.lista = self._rotulado(caixa, _("Comparison"), lambda: ListaLateral(self, linhas, altura=330), 1)
		botoes = wx.BoxSizer(wx.HORIZONTAL)
		b_copiar = wx.Button(self, label=_("Copy &all"))
		b_copiar.Bind(wx.EVT_BUTTON, lambda e: copiar("\n".join(map(lin.texto_inicial, self.lista.linhas))))
		botoes.Add(b_copiar, 0, wx.RIGHT, 8)
		botoes.Add(wx.Button(self, wx.ID_CANCEL, _("&Close")))
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
		self.SetSizerAndFit(caixa)
		self.lista.SetFocus()


class ConfirmarDialog(wx.Dialog):
	"""Pergunta com Sim e Nao. A caixa pronta do Windows, com so dois botoes, ignora o Escape;
	aqui ele vale Nao, que e tambem o botao em foco."""

	def __init__(self, pai, titulo, texto):
		super().__init__(pai, title=titulo)
		caixa = wx.BoxSizer(wx.VERTICAL)
		pergunta = wx.StaticText(self, label=texto)
		pergunta.Wrap(420)
		caixa.Add(pergunta, 0, wx.ALL, 12)
		botoes = wx.BoxSizer(wx.HORIZONTAL)
		sim = wx.Button(self, wx.ID_YES, _("&Yes"))
		sim.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_YES))
		nao = wx.Button(self, wx.ID_NO, _("&No"))
		nao.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_NO))
		botoes.Add(sim, 0, wx.RIGHT, 8)
		botoes.Add(nao)
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self.SetSizerAndFit(caixa)
		self.SetEscapeId(wx.ID_NO)
		nao.SetDefault()
		nao.SetFocus()


class AlertaDialog(wx.Dialog):
	"""Criar ou editar um alerta. So fecha com OK se `confirmar` aceitar."""

	def __init__(self, pai, alertas, alerta, confirmar):
		self._alertas, self._a, self._confirmar = alertas, alerta, confirmar
		editar = "id" in alerta
		super().__init__(pai, title=(_("Edit alert: {nome}") if editar else _("Create alert: {nome}")).format(
			nome=ale.nome_de(alerta)))
		caixa = wx.BoxSizer(wx.VERTICAL)

		def campo(rotulo, controle):
			caixa.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.TOP, 8)
			c = controle()
			caixa.Add(c, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
			return c
		# Campo so de leitura, e nao texto solto: o NVDA o le ao abrir e da para voltar a ele com Tab.
		self._preco = campo(_("Current price:"), lambda: wx.TextCtrl(self, style=wx.TE_READONLY, size=(420, -1)))
		self.c_sentido = campo(_("&Notify me when the price:"), lambda: wx.Choice(self, choices=[_("rises to"), _("falls to")]))
		self.c_sentido.SetSelection(1 if alerta.get("sentido") == ale.DESCE else 0)
		self.c_tipo = campo(_("Alert &type:"), lambda: wx.Choice(self, choices=[_("by value"), _("by percentage")]))
		por_porcento = bool(alerta.get("porcento"))
		self.c_tipo.SetSelection(int(por_porcento))
		self.c_tipo.Bind(wx.EVT_CHOICE, lambda e: self._rotular_valor())
		inicial = ""
		if editar:
			inicial = num.por_cento(alerta["porcento"])[:-1] if por_porcento else num.numero(
				alerta["alvo"], num.casas_de(alerta["alvo"]))
		self._rotulo_valor = wx.StaticText(self, label=self._texto_do_rotulo())
		caixa.Add(self._rotulo_valor, 0, wx.LEFT | wx.TOP, 8)
		self.c_valor = wx.TextCtrl(self, value=inicial)
		caixa.Add(self.c_valor, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
		if por_porcento:
			campo(_("Starting price, kept when you edit:"), lambda: wx.TextCtrl(self, style=wx.TE_READONLY,
				value=ale.partida_txt(alerta)))
		self.c_repetir = wx.CheckBox(self, label=_("Notify me &again if it happens again"))
		self.c_repetir.SetValue(alerta.get("repetir", False))
		caixa.Add(self.c_repetir, 0, wx.ALL, 8)
		aviso = alertas.aviso_de_cambio(alerta)
		if aviso:
			texto = wx.StaticText(self, label=aviso)
			texto.Wrap(420)
			caixa.Add(texto, 0, wx.ALL, 8)
		botoes = wx.StdDialogButtonSizer()
		ok = wx.Button(self, wx.ID_OK, _("&Save") if editar else _("&Create"))
		ok.SetDefault()
		ok.Bind(wx.EVT_BUTTON, self._ok)
		botoes.AddButton(ok)
		botoes.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
		botoes.Realize()
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self._mostrar_preco()
		self.SetSizerAndFit(caixa)
		self._relogio = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda e: self._mostrar_preco(), self._relogio)
		self._relogio.Start(1000)
		self.c_sentido.SetFocus()

	def _texto_do_rotulo(self):
		return _("&Percentage from the current price:") if self.c_tipo.GetSelection() else _("&Value, in {moeda}:").format(
			moeda=moedas.UNIDADES[self._a["moeda"]][1])

	def _rotular_valor(self):
		self._rotulo_valor.SetLabel(self._texto_do_rotulo())

	def _mostrar_preco(self):
		valor = self._alertas.valor_agora(self._a)
		texto = _("not available") if valor is None else num.preco(valor, self._a["moeda"])
		# Em foco, nao muda: o NVDA leria sozinho.
		if texto != self._preco.GetValue() and not self._preco.HasFocus():
			self._preco.ChangeValue(texto)

	def Destroy(self):
		self._relogio.Stop()
		return super().Destroy()

	def _ok(self, evento):
		motivo = self._confirmar(ale.DESCE if self.c_sentido.GetSelection() else ale.SOBE,
			num.ler(self.c_valor.GetValue().strip().rstrip("%")), self.c_repetir.GetValue(), bool(self.c_tipo.GetSelection()))
		if motivo:
			self.c_valor.SetFocus()
			falar_depois(motivo)
		else:
			self.EndModal(wx.ID_OK)


class SimularDialog(wx.Dialog):
	"""Pergunta quanto, desde quando e com que taxa, para "E se eu tivesse comprado?" ou para
	"Simular compras mensais". So fecha com OK se os campos derem um numero valido."""

	def __init__(self, pai, titulo, moeda, periodos, rotulo_valor):
		super().__init__(pai, title=titulo)
		self._periodos = periodos
		caixa = wx.BoxSizer(wx.VERTICAL)

		def campo(rotulo, controle):
			caixa.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.TOP, 8)
			c = controle()
			caixa.Add(c, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
			return c
		self.c_valor = campo(rotulo_valor.format(moeda=moedas.UNIDADES[moeda][1]), lambda: wx.TextCtrl(self))
		self.c_periodo = campo(_("How &long ago:"), lambda: wx.Choice(self,
			choices=[lin.NOMES_DOS_PERIODOS[p] for p in periodos]))
		self.c_periodo.SetSelection(0)
		self.c_taxa = campo(_("&Fee, in percent:"), lambda: wx.TextCtrl(self, value="0"))
		botoes = wx.StdDialogButtonSizer()
		ok = wx.Button(self, wx.ID_OK, _("&Simulate"))
		ok.SetDefault()
		ok.Bind(wx.EVT_BUTTON, self._ok)
		botoes.AddButton(ok)
		botoes.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
		botoes.Realize()
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self.SetSizerAndFit(caixa)
		self.c_valor.SetFocus()

	def _ok(self, evento):
		if self._validar():
			self.EndModal(wx.ID_OK)

	def _validar(self):
		investido = num.ler(self.c_valor.GetValue())
		if not investido or investido <= 0:
			self.c_valor.SetFocus()
			falar_depois(_("Type a value greater than zero, for example 100 or 12.50."))
			return False
		bruto = self.c_taxa.GetValue().strip().rstrip("%")
		taxa = Decimal(0) if not bruto else num.ler(bruto)
		if taxa is None or taxa < 0 or taxa >= 100:
			self.c_taxa.SetFocus()
			falar_depois(_("Type a fee of 0% or more, below 100%, for example 0 or 1.5."))
			return False
		self._valores = (investido, self._periodos[self.c_periodo.GetSelection()], taxa / 100)
		return True

	def valores(self):
		"""(investido, periodo, taxa de 0 a 1), valido depois de um OK."""
		return self._valores


class SimulacaoDialog(_DialogoComLista):
	"""Mostra o resultado de "E se eu tivesse comprado?" ou de "Simular compras mensais": a
	linha curta fala tudo, e a seta direita leva a cada numero em separado, para ouvir de novo
	sem reler o resultado inteiro."""

	def __init__(self, pai, titulo, linha):
		super().__init__(pai, titulo)
		caixa = wx.BoxSizer(wx.VERTICAL)
		self.lista = self._rotulado(caixa, _("Result"), lambda: ListaLateral(self, [linha]), 1)
		caixa.Add(wx.Button(self, wx.ID_CANCEL, _("&Close")), 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
		self.SetSizerAndFit(caixa)
		self.lista.SetFocus()


class SaldoDialog(wx.Dialog):
	"""Pede o saldo inicial da carteira de treino, ao criar ou ao recomecar."""

	def __init__(self, pai, titulo, moeda, rotulo_ok):
		super().__init__(pai, title=titulo)
		caixa = wx.BoxSizer(wx.VERTICAL)
		caixa.Add(wx.StaticText(self, label=_("&Starting balance, in {moeda}:").format(
			moeda=moedas.UNIDADES[moeda][1])), 0, wx.LEFT | wx.TOP, 8)
		self.c_saldo = wx.TextCtrl(self)
		caixa.Add(self.c_saldo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
		botoes = wx.StdDialogButtonSizer()
		ok = wx.Button(self, wx.ID_OK, rotulo_ok)
		ok.SetDefault()
		ok.Bind(wx.EVT_BUTTON, self._ok)
		botoes.AddButton(ok)
		botoes.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
		botoes.Realize()
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self.SetSizerAndFit(caixa)
		self.c_saldo.SetFocus()

	def _ok(self, evento):
		saldo = num.ler(self.c_saldo.GetValue())
		if not saldo or saldo <= 0:
			self.c_saldo.SetFocus()
			falar_depois(_("Type a value greater than zero, for example 100 or 12.50."))
			return
		self._saldo = saldo
		self.EndModal(wx.ID_OK)

	def saldo(self):
		"""O saldo digitado, valido depois de um OK."""
		return self._saldo


def _taxa_de(controle):
	"""Taxa digitada, de 0 a 1, ou None se o campo estiver invalido."""
	bruto = controle.GetValue().strip().rstrip("%")
	taxa = Decimal(0) if not bruto else num.ler(bruto)
	return None if taxa is None or taxa < 0 or taxa >= 100 else taxa / 100


class ComprarDialog(wx.Dialog):
	"""Comprar uma criptomoeda na carteira de treino. O preco segue ao vivo, como no alerta,
	enquanto a tela estiver aberta."""

	def __init__(self, pai, servico, item):
		self._s, self._item = servico, item
		super().__init__(pai, title=_("Buy: {nome}").format(
			nome=moedas.nome_falavel(item["nome"], item["sigla"], item["id"])))
		caixa = wx.BoxSizer(wx.VERTICAL)

		def campo(rotulo, controle):
			caixa.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.TOP, 8)
			c = controle()
			caixa.Add(c, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
			return c
		self._preco = campo(_("Buy price now:"), lambda: wx.TextCtrl(self, style=wx.TE_READONLY, size=(420, -1)))
		self.c_valor = campo(_("&How much to spend, in {moeda}:").format(moeda=moedas.UNIDADES[servico.moeda][1]),
			lambda: wx.TextCtrl(self))
		self.c_taxa = campo(_("&Fee, in percent:"), lambda: wx.TextCtrl(self, value="0"))
		self._receberia = campo(_("You would get approximately:"), lambda: wx.TextCtrl(
			self, style=wx.TE_READONLY, size=(420, -1)))
		self.c_valor.Bind(wx.EVT_TEXT, lambda e: self._calcular())
		self.c_taxa.Bind(wx.EVT_TEXT, lambda e: self._calcular())
		botoes = wx.StdDialogButtonSizer()
		ok = wx.Button(self, wx.ID_OK, _("&Buy"))
		ok.SetDefault()
		ok.Bind(wx.EVT_BUTTON, self._ok)
		botoes.AddButton(ok)
		botoes.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
		botoes.Realize()
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self._mostrar_preco()
		self.SetSizerAndFit(caixa)
		self._relogio = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda e: self._mostrar_preco(), self._relogio)
		self._relogio.Start(1000)
		self.c_valor.SetFocus()

	def _mostrar_preco(self):
		preco = self._s.carteira.preco_compra(self._item)
		texto = _("not available") if preco is None else num.preco(preco, self._s.moeda)
		if texto != self._preco.GetValue() and not self._preco.HasFocus():
			self._preco.ChangeValue(texto)
		self._calcular()

	def _calcular(self):
		preco, valor, taxa = self._s.carteira.preco_compra(self._item), num.ler(self.c_valor.GetValue()), _taxa_de(self.c_taxa)
		if preco and valor and taxa is not None:
			texto = "%s %s" % (num.razao(valor * (1 - taxa) / preco), self._item["sigla"])
		else:
			texto = _("not available")
		if not self._receberia.HasFocus():
			self._receberia.ChangeValue(texto)

	def Destroy(self):
		self._relogio.Stop()
		return super().Destroy()

	def _ok(self, evento):
		valor = num.ler(self.c_valor.GetValue())
		if not valor or valor <= 0:
			self.c_valor.SetFocus()
			falar_depois(_("Type a value greater than zero, for example 100 or 12.50."))
			return
		taxa = _taxa_de(self.c_taxa)
		if taxa is None:
			self.c_taxa.SetFocus()
			falar_depois(_("Type a fee of 0% or more, below 100%, for example 0 or 1.5."))
			return
		self._valores = (valor, taxa)
		self.EndModal(wx.ID_OK)

	def valores(self):
		"""(quanto gastar, taxa de 0 a 1), validos depois de um OK."""
		return self._valores


class VenderDialog(wx.Dialog):
	"""Vender uma posicao da carteira de treino, tudo ou uma parte. O preco segue ao vivo
	enquanto a tela estiver aberta."""

	def __init__(self, pai, servico, posicao):
		self._s, self._posicao = servico, posicao
		item = posicao["item"]
		super().__init__(pai, title=_("Sell: {nome}").format(nome=moedas.nome_falavel(item["nome"], item["sigla"], item["id"])))
		caixa = wx.BoxSizer(wx.VERTICAL)

		def campo(rotulo, controle):
			caixa.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.TOP, 8)
			c = controle()
			caixa.Add(c, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
			return c
		self._preco = campo(_("Sell price now:"), lambda: wx.TextCtrl(self, style=wx.TE_READONLY, size=(420, -1)))
		texto_tem = wx.StaticText(self, label=_("You have {quantidade} {sigla}.").format(
			quantidade=num.razao(posicao["quantidade"]), sigla=item["sigla"]))
		caixa.Add(texto_tem, 0, wx.LEFT | wx.TOP, 8)
		self.c_tudo = wx.CheckBox(self, label=_("Sell &all of it"))
		self.c_tudo.SetValue(True)
		caixa.Add(self.c_tudo, 0, wx.ALL, 8)
		self.c_quantidade = campo(_("&Quantity to sell, in {sigla}:").format(sigla=item["sigla"]),
			lambda: wx.TextCtrl(self, value=num.razao(posicao["quantidade"])))
		self.c_quantidade.Enable(False)
		self.c_taxa = campo(_("&Fee, in percent:"), lambda: wx.TextCtrl(self, value="0"))
		self._receberia = campo(_("You would get approximately:"), lambda: wx.TextCtrl(
			self, style=wx.TE_READONLY, size=(420, -1)))
		self.c_tudo.Bind(wx.EVT_CHECKBOX, self._mudou_tudo)
		self.c_quantidade.Bind(wx.EVT_TEXT, lambda e: self._calcular())
		self.c_taxa.Bind(wx.EVT_TEXT, lambda e: self._calcular())
		botoes = wx.StdDialogButtonSizer()
		ok = wx.Button(self, wx.ID_OK, _("&Sell"))
		ok.SetDefault()
		ok.Bind(wx.EVT_BUTTON, self._ok)
		botoes.AddButton(ok)
		botoes.AddButton(wx.Button(self, wx.ID_CANCEL, _("Cancel")))
		botoes.Realize()
		caixa.Add(botoes, 0, wx.ALIGN_CENTER | wx.ALL, 8)
		self._mostrar_preco()
		self.SetSizerAndFit(caixa)
		self._relogio = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda e: self._mostrar_preco(), self._relogio)
		self._relogio.Start(1000)
		self.c_tudo.SetFocus()

	def _mudou_tudo(self, evento):
		self.c_quantidade.Enable(not self.c_tudo.GetValue())
		if self.c_tudo.GetValue():
			self.c_quantidade.ChangeValue(num.razao(self._posicao["quantidade"]))
		self._calcular()

	def _quantidade(self):
		if self.c_tudo.GetValue():
			return self._posicao["quantidade"]
		return num.ler(self.c_quantidade.GetValue())

	def _mostrar_preco(self):
		preco = self._s.carteira.preco_venda(self._posicao["item"])
		texto = _("not available") if preco is None else num.preco(preco, self._s.moeda)
		if texto != self._preco.GetValue() and not self._preco.HasFocus():
			self._preco.ChangeValue(texto)
		self._calcular()

	def _calcular(self):
		preco, quantidade, taxa = self._s.carteira.preco_venda(self._posicao["item"]), self._quantidade(), _taxa_de(self.c_taxa)
		if preco and quantidade and taxa is not None:
			texto = num.preco(quantidade * preco * (1 - taxa), self._s.moeda)
		else:
			texto = _("not available")
		if not self._receberia.HasFocus():
			self._receberia.ChangeValue(texto)

	def Destroy(self):
		self._relogio.Stop()
		return super().Destroy()

	def _ok(self, evento):
		tudo = self.c_tudo.GetValue()
		quantidade = None if tudo else num.ler(self.c_quantidade.GetValue())
		if not tudo and (not quantidade or quantidade <= 0 or quantidade > self._posicao["quantidade"]):
			self.c_quantidade.SetFocus()
			falar_depois(_("Type a quantity greater than zero, up to how much you have, {quantidade} {sigla}.").format(
				quantidade=num.razao(self._posicao["quantidade"]), sigla=self._posicao["item"]["sigla"]))
			return
		taxa = _taxa_de(self.c_taxa)
		if taxa is None:
			self.c_taxa.SetFocus()
			falar_depois(_("Type a fee of 0% or more, below 100%, for example 0 or 1.5."))
			return
		self._valores = (quantidade, taxa)
		self.EndModal(wx.ID_OK)

	def valores(self):
		"""(quantidade ou None para tudo, taxa de 0 a 1), validos depois de um OK."""
		return self._valores


def escolher_moeda_padrao(pai):
	"""Primeira abertura. Devolve o codigo, ou "" se a pessoa desistir."""
	codigos = moedas.MOEDAS_PADRAO
	with wx.SingleChoiceDialog(pai, _("In which currency do you want to hear prices? You can change it later in the NVDA settings, "
		"Market Tools category."), _("Market Tools: default currency"), [moedas.NOMES[c] for c in codigos]) as d:
		return codigos[d.GetSelection()] if d.ShowModal() == wx.ID_OK else ""


class Janela(wx.Dialog):
	ABAS = ("favoritos", "criptos", "moedas", "alertas", "carteira")

	def __init__(self, pai, servico):
		super().__init__(pai, title="Market Tools", style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.s = servico
		self._achados = None  # ids de uma busca em todas as moedas, ou None
		self._base = []       # ids mostrados em Criptos, na ordem escolhida
		self._ocupada = False
		self._comparacao = None  # a janela de comparar, se estiver aberta
		self._moeda = servico.moeda
		self.abas = wx.Notebook(self)
		self._criar_favoritos()
		self._criar_criptos()
		self._criar_moedas()
		self._criar_acompanhamento()
		self._criar_carteira()
		self.listas = {"favoritos": self.l_favoritos, "criptos": self.l_criptos, "moedas": self.l_moedas,
			"alertas": self.l_alertas, "carteira": self.l_carteira}
		# Sem letra de atalho: ela levaria o foco da lista para o botao.
		self.b_fontes = wx.Button(self, label=_("Sources and notices"))
		self.b_fontes.Bind(wx.EVT_BUTTON, lambda e: self._mostrar(
			TextoDialog(self, _("Sources and notices"), textos.CREDITOS), self.b_fontes))
		fechar = wx.Button(self, wx.ID_CLOSE, _("&Close"))
		fechar.Bind(wx.EVT_BUTTON, lambda e: self.Close())
		geral = wx.BoxSizer(wx.VERTICAL)
		geral.Add(self.abas, 1, wx.EXPAND | wx.ALL, 8)
		geral.Add(LinhaDesenhada(self, textos.CREDITO_CURTO), 0, wx.LEFT | wx.BOTTOM, 8)
		botoes = wx.BoxSizer(wx.HORIZONTAL)
		botoes.Add(self.b_fontes, 0, wx.RIGHT, 8)
		botoes.Add(fechar)
		geral.Add(botoes, 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
		self.SetSizerAndFit(geral)
		self.Bind(wx.EVT_CHAR_HOOK, self._tecla)
		self.Bind(wx.EVT_CLOSE, self._fechar)
		self.abas.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._trocou_aba)
		self.s.aba, self.s.vizinhanca, self.s.ao_mudar = "favoritos", self._vizinhas, self._chegou
		self.relogio = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, self._tique, self.relogio)
		self._batidas = 0
		self.relogio.Start(1000)
		self.s.tique()

	def _tique(self, evento):
		self.s.tique()
		self._batidas += 1
		if self._batidas % 15 == 0:
			# Mesmo sem nada novo, um preco que ficou velho precisa ganhar o horario.
			self._redesenhar()

	def _minima(self):
		d = self.s.dados
		return d.minima if d.falar_foco else None

	# ---- Montagem ------------------------------------------------------------

	def _pagina(self, titulo):
		painel = wx.Panel(self.abas)
		painel.SetSizer(wx.BoxSizer(wx.VERTICAL))
		self.abas.AddPage(painel, titulo)
		return painel, painel.GetSizer()

	@staticmethod
	def _rotulado(painel, linha, rotulo, controle):
		# O rotulo vem logo antes do controle: e assim que o NVDA descobre o nome dele.
		linha.Add(wx.StaticText(painel, label=rotulo), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
		c = controle()
		linha.Add(c, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 4)
		return c

	def _lista(self, painel, caixa, rotulo, linhas):
		caixa.Add(wx.StaticText(painel, label=rotulo), 0, wx.LEFT | wx.TOP, 8)
		lista = ListaLateral(painel, linhas, minima=self._minima)
		lista.Bind(wx.EVT_CONTEXT_MENU, lambda e: self._acoes())
		caixa.Add(lista, 1, wx.EXPAND | wx.ALL, 8)
		return lista

	def _criar_favoritos(self):
		painel, caixa = self._pagina(_("Favorites"))
		self.l_favoritos = self._lista(painel, caixa, _("Favorites"), self._linhas_favoritos())

	def _criar_criptos(self):
		painel, caixa = self._pagina(_("Crypto"))
		linha = wx.BoxSizer(wx.HORIZONTAL)
		self.c_busca = self._rotulado(painel, linha, _("&Search by name or symbol:"), lambda: wx.TextCtrl(painel))
		self.b_todas = wx.Button(painel, label=_("Search &all coins"))
		linha.Add(self.b_todas, 0, wx.LEFT, 8)
		caixa.Add(linha, 0, wx.TOP, 8)
		linha = wx.BoxSizer(wx.HORIZONTAL)
		self.c_ordem = self._rotulado(painel, linha, _("S&how:"), lambda: wx.Choice(painel, choices=[
			_("The largest"), _("Biggest gains in 24 hours"), _("Biggest losses in 24 hours")]))
		self.c_ordem.SetSelection(0)
		self.c_de = self._rotulado(painel, linha, _("Mi&nimum price:"), lambda: wx.TextCtrl(painel))
		self.c_ate = self._rotulado(painel, linha, _("Ma&ximum price:"), lambda: wx.TextCtrl(painel))
		self.b_limpar = wx.Button(painel, label=_("Clear search and &filters"))
		linha.Add(self.b_limpar, 0, wx.LEFT, 8)
		caixa.Add(linha, 0, wx.TOP, 8)
		self.l_criptos = self._lista(painel, caixa, _("Crypto"), self._linhas_criptos(True))
		self.c_busca.Bind(wx.EVT_TEXT, self._digitou_busca)
		self.c_ordem.Bind(wx.EVT_CHOICE, lambda e: self._filtrar())
		for c in (self.c_de, self.c_ate):
			c.Bind(wx.EVT_TEXT, lambda e: self._filtrar())
		self.b_todas.Bind(wx.EVT_BUTTON, lambda e: self._buscar_todas())
		self.b_limpar.Bind(wx.EVT_BUTTON, lambda e: self._limpar_filtros())

	def _criar_moedas(self):
		painel, caixa = self._pagina(_("Currencies"))
		self.l_moedas = self._lista(painel, caixa, _("Currencies"), self._linhas_moedas())
		nomes = [moedas.NOMES[m] for m in fon.FIAT]
		linha = wx.BoxSizer(wx.HORIZONTAL)
		self.c_valor = self._rotulado(painel, linha, _("Amount to con&vert:"), lambda: wx.TextCtrl(painel, value="1"))
		self.c_origem = self._rotulado(painel, linha, _("&From:"), lambda: wx.Choice(painel, choices=nomes))
		self.c_destino = self._rotulado(painel, linha, _("&To:"), lambda: wx.Choice(painel, choices=nomes))
		destino = self.s.moeda
		self.c_destino.SetSelection(fon.FIAT.index(destino))
		self.c_origem.SetSelection(fon.FIAT.index("EUR" if destino == "USD" else "USD"))
		botao = wx.Button(painel, label=_("Co&nvert"))
		botao.Bind(wx.EVT_BUTTON, lambda e: self._converter())
		linha.Add(botao, 0, wx.LEFT, 8)
		caixa.Add(linha, 0, wx.BOTTOM, 4)
		linha = wx.BoxSizer(wx.HORIZONTAL)
		self.c_resultado = self._rotulado(painel, linha, _("Result:"),
			lambda: wx.TextCtrl(painel, style=wx.TE_READONLY, size=(560, -1)))
		caixa.Add(linha, 0, wx.BOTTOM, 8)

	def _criar_acompanhamento(self):
		painel, caixa = self._pagina(_("Tracking"))
		self.l_alertas = self._lista(painel, caixa, _("Tracking"), self._linhas_alertas())
		linha = wx.BoxSizer(wx.HORIZONTAL)
		self.b_pausar = wx.Button(painel, label=_("&Pause all"))
		self.b_pausar.Bind(wx.EVT_BUTTON, lambda e: self._pausar_todos())
		self.b_historico = wx.Button(painel, label=_("C&lear history"))
		self.b_historico.Bind(wx.EVT_BUTTON, lambda e: self._limpar_historico())
		linha.Add(self.b_pausar, 0, wx.LEFT, 8)
		linha.Add(self.b_historico, 0, wx.LEFT, 8)
		caixa.Add(linha, 0, wx.BOTTOM, 8)
		self._rotular_pausar()

	def _criar_carteira(self):
		painel, caixa = self._pagina(_("Wallet"))
		self.l_carteira = self._lista(painel, caixa, _("Wallet"), self._linhas_carteira())
		linha = wx.BoxSizer(wx.HORIZONTAL)
		self.b_comprar = wx.Button(painel, label=_("&Buy..."))
		self.b_comprar.Bind(wx.EVT_BUTTON, lambda e: self._comprar())
		self.b_recomecar = wx.Button(painel, label=_("&Start over..."))
		self.b_recomecar.Bind(wx.EVT_BUTTON, lambda e: self._recomecar_carteira())
		linha.Add(self.b_comprar, 0, wx.LEFT, 8)
		linha.Add(self.b_recomecar, 0, wx.LEFT, 8)
		caixa.Add(linha, 0, wx.BOTTOM, 8)

	# ---- Linhas --------------------------------------------------------------

	def _linhas_alertas(self):
		a = self.s.alertas
		return [lin.LinhaAlerta(self.s, x) for x in a.lista] + [lin.LinhaDisparo(self.s, x) for x in a.disparos] or [
			lin.LinhaTexto(_("No alerts. In Favorites or Crypto, press Enter on a coin and choose Create alert."))]

	def _linhas_carteira(self):
		c = self.s.carteira
		if not c.criada():
			return [lin.LinhaTexto(_("No wallet yet. Press the Buy button to create one, with an initial balance."))]
		if c.moeda_diferente():
			return [lin.LinhaTexto(c.motivo_sem_operar())]
		return [lin.LinhaSaldo(self.s)] + [lin.LinhaPosicao(self.s, i, p) for i, p in c.posicoes()]

	def _todos_pausados(self):
		return bool(self.s.alertas.lista) and not self.s.alertas.ligados()

	def _rotular_pausar(self):
		rotulo = _("&Resume all") if self._todos_pausados() else _("&Pause all")
		if self.b_pausar.GetLabel() != rotulo:
			self.b_pausar.SetLabel(rotulo)

	def _linhas_favoritos(self):
		return [lin.linha_de(self.s, f) for f in self.s.favoritos] or [lin.LinhaTexto(
			_("No favorites yet. Use Control+Tab to go to Crypto or Currencies, and press Enter on a coin to "
				"add it."))]

	def _linhas_criptos(self, refazer=False):
		"""A ordem so muda quando a pessoa mexe nos filtros: um preco novo nao pode trocar
		as linhas de lugar enquanto ela le."""
		s = self.s
		origem = self._achados if self._achados is not None else s.maiores
		if not origem:
			if self._achados is not None:
				return [lin.LinhaTexto(_("No coins found."))]
			erro = s.erro_de("coingecko")
			return [lin.LinhaTexto(mensagem_de_erro("CoinGecko", erro) + " " + _("Press F5 to try again.") if erro
				else _("Checking CoinGecko"))]
		if refazer or not self._base:
			self._base = self._aplicar_filtros(origem)
		return [lin.LinhaCripto(s, s.item_cripto(i)) for i in self._base if i in s.mercado] or [
			lin.LinhaTexto(_("None of the top 100 matches the search and filters. To look for others, use the Search all "
				"coins button.") if self._achados is None
				else _("No coins found."))]

	def _aplicar_filtros(self, ids):
		linhas = []
		for i in ids:
			if i in self.s.mercado:
				# Filtra pelos mesmos numeros que a linha mostra, sejam da Kraken ou da CoinGecko.
				f = self.s.ficha(self.s.item_cripto(i))
				linhas.append(dict(self.s.mercado[i], preco=f["cotacao"] and f["cotacao"].valor,
					var24=None if isinstance(f["var24"], str) else f["var24"]))
		busca = sem_acentos(self.c_busca.GetValue().strip())
		if busca and self._achados is None:
			linhas = [l for l in linhas if busca in sem_acentos(l["nome"]) or busca in l["sigla"].casefold()]
		de, ate = num.ler(self.c_de.GetValue()), num.ler(self.c_ate.GetValue())
		if de is not None:
			linhas = [l for l in linhas if l["preco"] and l["preco"] >= de]
		if ate is not None:
			linhas = [l for l in linhas if l["preco"] and l["preco"] <= ate]
		ordem = self.c_ordem.GetSelection()
		if ordem == 1:
			linhas = sorted((l for l in linhas if l["var24"] and l["var24"] > 0), key=lambda l: -l["var24"])
		elif ordem == 2:
			linhas = sorted((l for l in linhas if l["var24"] and l["var24"] < 0), key=lambda l: l["var24"])
		return [l["id"] for l in linhas]

	def _linhas_moedas(self):
		return [lin.LinhaMoeda(self.s, m) for m in fon.FIAT if m != self.s.moeda]

	def _aba(self):
		return self.ABAS[max(self.abas.GetSelection(), 0)]

	def lista_atual(self):
		return self.listas[self._aba()]

	def _vizinhas(self):
		"""Criptomoedas da aba aberta, da mais perto a mais longe da que esta em foco."""
		lista = self.l_favoritos if self._aba() == "favoritos" else self.l_criptos
		linhas = [l if l.item and l.item["tipo"] == "cripto" else lin.LinhaTexto("") for l in lista.linhas]
		i = max(lista.GetFocusedItem(), 0)
		return [l.item for _d, l in sorted(((abs(n - i), l) for n, l in enumerate(linhas) if l.item), key=lambda x: x[0])]

	# ---- Novidades -----------------------------------------------------------

	def _chegou(self):
		"""Algo novo chegou da internet."""
		if not self or self.IsBeingDeleted():
			return
		if self._moeda != self.s.moeda:  # mudou nas Preferencias
			self._moeda, self._achados, self._base = self.s.moeda, None, []
			self.s.tique()
		self._redesenhar()
		if self._comparacao:
			self._comparacao.lista.atualizar()
		self.s.mudou_tela()

	def _redesenhar(self):
		escondidas = {c for c, visivel in self.s.dados.informacoes if not visivel}
		for lista in (self.l_favoritos, self.l_criptos):
			if lista.campo in escondidas:  # a pessoa a escondeu nas Preferencias
				lista.campo = inf.PRIMEIRA
		self.l_favoritos.definir(self._linhas_favoritos())
		self.l_criptos.definir(self._linhas_criptos())
		self.l_moedas.definir(self._linhas_moedas())
		self.l_alertas.definir(self._linhas_alertas())
		self.l_carteira.definir(self._linhas_carteira())
		self._rotular_pausar()

	def _entrou_na_carteira(self):
		"""Primeira vez que a aba Carteira abre sem carteira criada: pergunta o saldo inicial."""
		if self._aba() == "carteira" and not self.s.carteira.criada():
			wx.CallAfter(self._criar_carteira_dialog)

	def _trocou_aba(self, evento):
		self.s.aba = self._aba()
		self.s.tique()
		self._redesenhar()
		evento.Skip()
		self._entrou_na_carteira()

	def _mudar_aba(self, passo):
		self.abas.ChangeSelection((self.abas.GetSelection() + passo) % len(self.ABAS))
		self.s.aba = self._aba()
		self.s.tique()
		self._redesenhar()  # a aba que entra mostra exatamente o que a outra mostrava
		# O nome da lista e o nome da aba: o NVDA diz os dois de uma vez.
		self.lista_atual().SetFocus()
		self._entrou_na_carteira()

	# ---- Busca, filtros e conversor ------------------------------------------

	def _filtrar(self):
		self.l_criptos.definir(self._linhas_criptos(True))

	def _digitou_busca(self, evento):
		self._achados = None
		self._filtrar()

	def _limpar_filtros(self):
		for c in (self.c_busca, self.c_de, self.c_ate):
			c.ChangeValue("")
		self.c_ordem.SetSelection(0)
		self._achados = None
		self._filtrar()
		ui.message(_("Search and filters cleared"))

	def _buscar_todas(self):
		texto = self.c_busca.GetValue().strip()
		if not texto:
			ui.message(_("Type a name or a symbol to search."))
			self.c_busca.SetFocus()
			return
		ui.message(_("Searching"))

		def fim(ids, erro):
			if not self or self.IsBeingDeleted():
				return
			if erro:
				ui.message(mensagem_de_erro("CoinGecko", erro))
				return
			if self.c_busca.GetValue().strip() != texto:
				return  # a pessoa ja escreveu outra coisa
			self._achados = ids
			self._filtrar()
			if self._aba() == "criptos":
				self.l_criptos.SetFocus()
		self.s.buscar(texto, fim)

	def _enter_na_busca(self):
		"""Vai para a lista; se nada das 100 maiores combinar, busca em todas."""
		if any(l.item for l in self.l_criptos.linhas):
			self.l_criptos.SetFocus()
		else:
			self._buscar_todas()

	def _converter(self):
		valor = num.ler(self.c_valor.GetValue())
		if valor is None:
			ui.message(_("Type a number, for example 100 or 12.50."))
			self.c_valor.SetFocus()
			return
		de, para = fon.FIAT[self.c_origem.GetSelection()], fon.FIAT[self.c_destino.GetSelection()]
		r = self.s.converter(valor, de, para)
		if r is None:
			erro = self.s.erro_de("frankfurter")
			texto = mensagem_de_erro("Frankfurter", erro) if erro else _("The rates have not arrived yet. Try again in a few seconds.")
		elif de == para:
			texto = _("{valor}: both currencies are the same").format(valor=num.preco(valor, de))
		else:
			texto = _("{valor}: {resultado}, reference rate of {data}, Frankfurter").format(
				valor=num.preco(valor, de), resultado=num.preco(r[0], para), data=num.data(r[1]))
		self.c_resultado.SetValue(texto)
		ui.message(texto)

	def _atualizar_tudo(self):
		ui.message(_("Updating"))

		def fim(falhas):
			if self and not self.IsBeingDeleted():
				ui.message(" ".join(mensagem_de_erro(f, e) for f, e in falhas) or _("Updated"))
		self.s.atualizar(fim)

	# ---- Teclas e acoes ------------------------------------------------------

	def _tecla(self, evento):
		kc, foco, lista = evento.GetKeyCode(), self.FindFocus(), self.lista_atual()
		if kc == wx.WXK_ESCAPE:
			self.Close()
		elif kc == wx.WXK_TAB and evento.ControlDown():
			self._mudar_aba(-1 if evento.ShiftDown() else 1)
		elif kc == wx.WXK_F5:
			self._atualizar_tudo()
		elif foco is lista and lista.tecla(evento):
			pass
		elif foco is lista and (kc in _ENTER or kc == wx.WXK_WINDOWS_MENU or (kc == wx.WXK_F10 and evento.ShiftDown())):
			self._acoes()
		elif foco is self.l_alertas and kc in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE) and not evento.HasAnyModifiers():
			if lista.linha() and lista.linha().registro:
				self._excluir(lista.linha())
		elif foco is self.c_busca and kc in _ENTER:
			self._enter_na_busca()
		elif foco in (self.c_de, self.c_ate, self.c_ordem) and kc in _ENTER:
			self.l_criptos.SetFocus()
		elif foco in (self.c_valor, self.c_origem, self.c_destino) and kc in _ENTER:
			self._converter()
		else:
			evento.Skip()

	def acoes_de(self, linha):
		"""[(codigo, rotulo)] do menu de acoes."""
		if isinstance(linha, lin.LinhaPosicao):
			return [("vender", _("&Sell...")), ("comparar_posicao", _("&Compare with a single purchase"))]
		if isinstance(linha, lin.LinhaAlerta):
			return [("pausar", _("&Resume") if linha.registro["pausado"] else _("&Pause")), ("editar", _("&Edit")),
				("excluir", _("&Delete")), ("copiar", _("&Copy this information")),
				("copiar_tudo", _("Copy all &information"))]
		if isinstance(linha, lin.LinhaDisparo):
			return [("excluir", _("&Delete from history")), ("copiar", _("&Copy this information")),
				("copiar_tudo", _("Copy all &information"))]
		item = linha.item
		favorito = self.s.favorito(item["tipo"], item["id"])
		acoes = [("favorito", _("Remove from &favorites") if favorito else _("Add to &favorites"))]
		# Nas moedas comuns da aba Moedas nao faz sentido; nos favoritos, a escolha explica por que.
		if item["tipo"] == "cripto" or self._aba() == "favoritos":
			acoes.append(("alerta", _("Create &alert")))
		acoes.append(("historico", _("View &history")))
		if item["tipo"] == "cripto" and self.s.par(item):
			acoes.append(("simular", _("What if I had &bought?")))
			acoes.append(("simular_mensal", _("Simulate &monthly purchases")))
		if item["tipo"] == "cripto":
			acoes.append(("comparar", _("Co&mpare with...")))
		if item["tipo"] == "cripto" and not self.s.par(item) and self.s.ficha(item)["var7"] == NAO_CALCULADO:
			acoes.append(("semana", _("Calculate &7 days")))
		acoes.append(("copiar", _("&Copy this information")))
		acoes.append(("copiar_tudo", _("Copy all &information")))
		acoes.append(("sobre", _("&What is this?")))
		return acoes

	def _acoes(self):
		lista = self.lista_atual()
		linha = lista.linha()
		if linha is None or not (linha.item or linha.registro) or self._ocupada:
			return
		menu, escolha = wx.Menu(), []
		for codigo, rotulo in self.acoes_de(linha):
			i = menu.Append(wx.ID_ANY, rotulo)
			self.Bind(wx.EVT_MENU, lambda e, c=codigo: escolha.append(c), i)
		# A informacao e a que a pessoa ouviu ao abrir o menu, e nao uma mais nova.
		campo, texto = lista.campo, lista.texto(lista.GetFocusedItem())
		self.PopupMenu(menu)
		menu.Destroy()
		if escolha:
			wx.CallAfter(self.executar, escolha[0], linha, campo, texto)

	def executar(self, acao, linha, campo, texto):
		if not self or self.IsBeingDeleted():
			return
		item = linha.item
		if acao == "favorito":
			falar_depois(_("{nome} added to favorites").format(nome=linha.nome) if self.s.alternar_favorito(item)
				else _("{nome} removed from favorites").format(nome=linha.nome))
			self.s.tique()
		elif acao == "copiar":
			copiar(texto)
		elif acao == "copiar_tudo":
			copiar(lin.texto_completo(linha))
		elif acao == "sobre":
			self._mostrar(TextoDialog(self, _("What is this? {nome}").format(nome=linha.nome), textos.explicar(item, campo)))
		elif acao == "semana":
			self._calcular_semana(linha)
		elif acao == "historico":
			self._historico(linha)
		elif acao == "simular":
			self._simular(linha)
		elif acao == "simular_mensal":
			self._simular_mensal(linha)
		elif acao == "alerta":
			self._criar_alerta(item)
		elif acao == "comparar":
			self._comparar(linha)
		elif acao == "editar":
			self._editar_alerta(linha.registro)
		elif acao == "pausar":
			a = linha.registro
			self.s.alertas.pausar(a, not a["pausado"])
			falar_depois(_("Alert paused") if a["pausado"] else _("Alert resumed"))
		elif acao == "excluir":
			self._excluir(linha)
		elif acao == "vender":
			self._vender(linha.registro)
		elif acao == "comparar_posicao":
			self._comparar_posicao(linha.registro)

	# ---- Alertas ---------------------------------------------------------------

	def _com_preco(self, modelo, abrir):
		"""Garante um preco novo da Kraken antes de abrir a janela do alerta."""
		if self._ocupada:
			return
		alertas = self.s.alertas
		alertas.em_edicao = (modelo["kraken"], modelo["moeda"])
		self._ocupada = True

		def fim(erro=None):
			if not self or self.IsBeingDeleted():
				return
			self._ocupada = False
			if alertas.valor_agora(modelo) is None:
				alertas.em_edicao = None
				falar_depois(mensagem_de_erro("Kraken", erro) if erro else _("I do not have the current Kraken price yet. Try again in a few seconds."))
			else:
				wx.CallAfter(lambda: self and abrir())
		if alertas.valor_agora(modelo) is not None:
			fim()
		else:
			falar_depois(_("Checking the price"))
			self.s.preparar_alertas(fim)

	def _criar_alerta(self, item):
		alertas = self.s.alertas
		motivo = alertas.motivo_de_recusa(item)
		if motivo:
			falar_depois(motivo)
			return
		modelo = alertas.modelo(item)
		self._com_preco(modelo, lambda: self._janela_de_alerta(modelo, lambda *v: alertas.criar(modelo, *v),
			_("Alert created: {nome}, {condicao}")))

	def _editar_alerta(self, a):
		modelo = dict(a)
		self._com_preco(modelo, lambda: self._janela_de_alerta(modelo, lambda *v: self.s.alertas.editar(a, *v),
			_("Alert saved: {nome}, {condicao}")))

	def _janela_de_alerta(self, modelo, confirmar, sucesso):
		feito = []

		def tentar(*escolhas):
			if "id" in modelo and not self.s.alertas.buscar(modelo["id"]):
				return _("This alert has already gone off or was deleted.")
			motivo = confirmar(*escolhas)
			if not motivo:
				# O alerta como ficou, com o alvo ja calculado se for por porcentagem.
				feito.append(dict(self.s.alertas.buscar(modelo["id"]) if "id" in modelo else self.s.alertas.lista[-1]))
			return motivo
		try:
			self._mostrar(AlertaDialog(self, self.s.alertas, modelo, tentar))
		finally:
			self.s.alertas.em_edicao = None
		if feito:
			falar_depois(sucesso.format(nome=ale.nome_de(feito[0]), condicao=ale.condicao_txt(feito[0])))

	def _confirmar(self, titulo, texto):
		d = ConfirmarDialog(self, titulo, texto)
		d.CentreOnParent()
		self._ocupada = True
		try:
			resposta = d.ShowModal()
		finally:
			d.Destroy()
			self._ocupada = False
		return resposta == wx.ID_YES

	def _excluir(self, linha):
		if self._ocupada:
			return
		alertas, r = self.s.alertas, linha.registro
		ativo = isinstance(linha, lin.LinhaAlerta)
		if self._confirmar(_("Delete alert") if ativo else _("Delete from history"),
				_("Delete {nome}, {condicao}?").format(nome=linha.nome, condicao=ale.condicao_txt(r))):
			(alertas.excluir if ativo else alertas.excluir_disparo)(r)
			falar_depois(_("Deleted"))
		self.l_alertas.SetFocus()

	def _pausar_todos(self):
		alertas = self.s.alertas
		if not alertas.lista:
			ui.message(_("There are no alerts."))
		elif self._todos_pausados():
			alertas.pausar_todos(False)
			falar_depois(_("All alerts were resumed"))
		elif self._confirmar(_("Pause all"), _("Pause all alerts? None of them will notify you until you resume them.")):
			alertas.pausar_todos(True)
			falar_depois(_("All alerts were paused"))

	def _limpar_historico(self):
		if not self.s.alertas.disparos:
			ui.message(_("The history is already empty."))
		elif self._confirmar(_("Clear history"), _("Delete all the alerts that have already gone off? The active ones stay.")):
			self.s.alertas.limpar_disparos()
			falar_depois(_("History cleared"))

	def _mostrar(self, dialogo, volta=None):
		"""Janela por cima desta; ao fechar, o foco vai para `volta` ou para a lista."""
		self._ocupada = True
		try:
			dialogo.CentreOnParent()
			dialogo.ShowModal()
		finally:
			dialogo.Destroy()
			if self:
				self._ocupada = False
				(volta or self.lista_atual()).SetFocus()

	def _calcular_semana(self, linha):
		falar_depois(_("Calculating"))

		def fim(erro):
			if not self or self.IsBeingDeleted():
				return
			if erro:
				falar_depois(mensagem_de_erro("CoinGecko", erro))
				return
			falar_depois(_("{nome}, in 7 days: {valor}").format(nome=linha.nome, valor=linha.valor("var7")))
		self.s.calcular_semana(linha.item, fim)

	def _historico(self, linha):
		if self._ocupada:
			return
		self._ocupada = True
		moeda = self.s.moeda
		falar_depois(_("Checking the history"))

		def fim(resultado, erro, fonte):
			if not self or self.IsBeingDeleted():
				return
			self._ocupada = False
			if erro:
				falar_depois(mensagem_de_erro(fonte, erro))
			elif moeda == self.s.moeda:
				# Fora da volta da internet: a janela modal seguraria os outros resultados.
				wx.CallAfter(lambda: self and self._mostrar(HistoricoDialog(
					self, self.s, linha.item, linha.nome, resultado, moeda)))
		self.s.historico(linha.item, 7, fim)

	def _comparar(self, linha):
		"""Escolhe a outra moeda e mostra as duas lado a lado."""
		s, item = self.s, linha.item
		favoritos = [f for f in s.favoritos if f["tipo"] == "cripto"]
		ids = {f["id"] for f in favoritos}
		itens = [i for i in favoritos + [s.item_cripto(x) for x in s.maiores if x not in ids] if i["id"] != item["id"]]
		if not itens:
			falar_depois(_("There is no other coin to compare yet. Wait for the Crypto list to load, or add another favorite."))
			return
		escolha, d = None, EscolherMoedaDialog(self, _("Compare {nome} with").format(nome=linha.nome), itens, ids)
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				escolha = d.escolhida()
		finally:
			d.Destroy()
			self._ocupada = False
		if not escolha:
			self.lista_atual().SetFocus()
			return
		s.periodos.comparando = [item, escolha]
		for i in s.periodos.comparando:
			if not s.par(i) and s.ficha(i)["var7"] == NAO_CALCULADO:
				s.calcular_semana(i, lambda erro: None)  # abrir a comparacao ja e pedir os 7 dias
		s.tique()
		self._comparacao = ComparacaoDialog(self, s, s.periodos.comparando)
		try:
			self._mostrar(self._comparacao)
		finally:
			self._comparacao, s.periodos.comparando = None, []

	def _abrir_simulacao(self, linha, titulo, periodos, rotulo_valor, simular, linha_do_resultado):
		"""Pergunta quanto, desde quando e com que taxa, roda `simular` e mostra o resultado numa
		lista, com `linha_do_resultado`. Usado por "E se eu tivesse comprado?" e "Simular compras
		mensais"."""
		if self._ocupada:
			return
		item = linha.item
		motivo = self.s.motivo_sem_simulacao(item)
		if motivo:
			falar_depois(motivo)
			return
		d, escolha = SimularDialog(self, titulo, self.s.moeda, periodos, rotulo_valor), None
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				escolha = d.valores()
		finally:
			d.Destroy()
			self._ocupada = False
		if not escolha:
			self.lista_atual().SetFocus()
			return
		valor, periodo, taxa = escolha
		moeda = self.s.moeda
		falar_depois(_("Calculating"))
		self._ocupada = True

		def fim(resultado, motivo):
			if not self or self.IsBeingDeleted():
				return
			self._ocupada = False
			if resultado is None:
				falar_depois(motivo)
			elif moeda == self.s.moeda:
				wx.CallAfter(lambda: self and self._mostrar(SimulacaoDialog(self, titulo, linha_do_resultado(resultado))))
		simular(item, periodo, valor, taxa, fim)

	def _simular(self, linha):
		"""Pergunta quanto, desde quando e com que taxa, e mostra "E se eu tivesse comprado?"."""
		self._abrir_simulacao(linha, _("What if I had bought? {nome}").format(nome=linha.nome), per.PERIODOS,
			_("&How much would you have invested, in {moeda}:"), self.s.simular, lin.LinhaSimulacao)

	def _simular_mensal(self, linha):
		"""Pergunta quanto por mes, desde quando e com que taxa, e mostra "Simular compras mensais"."""
		self._abrir_simulacao(linha, _("Monthly purchases: {nome}").format(nome=linha.nome), per.PERIODOS_MENSAIS,
			_("&Monthly amount, in {moeda}:"), self.s.simular_mensal, lin.LinhaSimulacaoMensal)

	# ---- Carteira de treino ----------------------------------------------------

	def _criar_carteira_dialog(self):
		"""Pergunta o saldo inicial. True se criou a carteira."""
		if not self or self.IsBeingDeleted() or self._ocupada:
			return False
		d, saldo = SaldoDialog(self, _("Create wallet"), self.s.moeda, _("&Create")), None
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				saldo = d.saldo()
		finally:
			d.Destroy()
			self._ocupada = False
		if saldo is None:
			if self._aba() == "carteira":
				self.l_carteira.SetFocus()
			return False
		self.s.carteira.criar(saldo)
		self._redesenhar()
		falar_depois(_("Wallet created"))
		self.l_carteira.SetFocus()
		return True

	def _recomecar_carteira(self):
		if self._ocupada:
			return
		if not self.s.carteira.criada():
			falar_depois(_("There is no wallet yet."))
			return
		if not self._confirmar(_("Start over"), _("Delete the whole wallet and start over with a new initial "
				"balance? This cannot be undone.")):
			self.l_carteira.SetFocus()
			return
		d, saldo = SaldoDialog(self, _("Start over"), self.s.moeda, _("&Start over")), None
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				saldo = d.saldo()
		finally:
			d.Destroy()
			self._ocupada = False
		if saldo is not None:
			self.s.carteira.recomecar(saldo)
			self._redesenhar()
			falar_depois(_("Wallet reset"))
		self.l_carteira.SetFocus()

	def _com_preco_carteira(self, par, abrir):
		"""Garante um preco novo da Kraken antes de abrir a compra ou a venda."""
		if self._ocupada:
			return
		self.s.carteira.em_operacao = par
		self._ocupada = True

		def fim(erro=None):
			if not self or self.IsBeingDeleted():
				return
			self._ocupada = False
			if self.s.ticker.get(par[1]) is None:
				self.s.carteira.em_operacao = None
				falar_depois(mensagem_de_erro("Kraken", erro) if erro else
					_("I do not have the current Kraken price yet. Try again in a few seconds."))
				self.l_carteira.SetFocus()
			else:
				wx.CallAfter(lambda: self and abrir())
		if self.s.ticker.get(par[1]) is not None:
			fim()
		else:
			falar_depois(_("Checking the price"))
			self.s.preparar_carteira(fim)

	def _comprar(self):
		if self._ocupada:
			return
		c = self.s.carteira
		if not c.criada():
			if not self._criar_carteira_dialog():
				return
		elif c.moeda_diferente():
			falar_depois(c.motivo_sem_operar())
			return
		favoritos = [f for f in self.s.favoritos if f["tipo"] == "cripto"]
		ids = {f["id"] for f in favoritos}
		itens = [i for i in favoritos + [self.s.item_cripto(x) for x in self.s.maiores if x not in ids] if self.s.par(i)]
		if not itens:
			falar_depois(_("There is no coin with a verified Kraken pair to buy yet. Wait for the Crypto list to "
				"load, or add one to favorites."))
			return
		d, escolha = EscolherMoedaDialog(self, _("Buy"), itens, ids, _("&Buy")), None
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				escolha = d.escolhida()
		finally:
			d.Destroy()
			self._ocupada = False
		if not escolha:
			self.l_carteira.SetFocus()
			return
		self._com_preco_carteira(self.s.par(escolha), lambda: self._comprar_dialogo(escolha))

	def _comprar_dialogo(self, item):
		d, escolha = ComprarDialog(self, self.s, item), None
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				escolha = d.valores()
		finally:
			d.Destroy()
			self._ocupada = False
			self.s.carteira.em_operacao = None
		if not escolha:
			self.l_carteira.SetFocus()
			return
		gastar, taxa = escolha
		motivo, resultado = self.s.carteira.comprar(item, gastar, taxa)
		if motivo:
			falar_depois(motivo)
		else:
			nome = moedas.nome_falavel(item["nome"], item["sigla"], item["id"])
			self._redesenhar()
			falar_depois(lin.texto_de_compra(nome, item["sigla"], self.s.moeda, resultado))
		self.l_carteira.SetFocus()

	def _vender(self, posicao):
		if self._ocupada:
			return
		item = posicao["item"]
		motivo = self.s.carteira.motivo_sem_operar(item)
		if motivo:
			falar_depois(motivo)
			return
		self._com_preco_carteira(self.s.par(item), lambda: self._vender_dialogo(posicao))

	def _vender_dialogo(self, posicao):
		d, escolha = VenderDialog(self, self.s, posicao), None
		self._ocupada = True
		try:
			d.CentreOnParent()
			if d.ShowModal() == wx.ID_OK:
				escolha = d.valores()
		finally:
			d.Destroy()
			self._ocupada = False
			self.s.carteira.em_operacao = None
		if not escolha:
			self.l_carteira.SetFocus()
			return
		quantidade, taxa = escolha
		item = posicao["item"]
		motivo, resultado = self.s.carteira.vender(item["id"], quantidade, taxa)
		if motivo:
			falar_depois(motivo)
		else:
			nome = moedas.nome_falavel(item["nome"], item["sigla"], item["id"])
			self._redesenhar()
			falar_depois(lin.texto_de_venda(nome, item["sigla"], self.s.moeda, resultado))
		self.l_carteira.SetFocus()

	def _comparar_posicao(self, posicao):
		if self._ocupada:
			return
		item = posicao["item"]
		motivo = self.s.carteira.motivo_sem_operar(item)
		if motivo:
			falar_depois(motivo)
			return
		self._com_preco_carteira(self.s.par(item), lambda: self._comparar_posicao_resultado(posicao))

	def _comparar_posicao_resultado(self, posicao):
		item = posicao["item"]
		self._ocupada = True
		falar_depois(_("Calculating"))

		def fim(resultado, motivo):
			if not self or self.IsBeingDeleted():
				return
			self._ocupada = False
			if resultado is None:
				falar_depois(motivo)
				self.l_carteira.SetFocus()
			else:
				nome = moedas.nome_falavel(item["nome"], item["sigla"], item["id"])
				titulo = _("Compare with a single purchase: {nome}").format(nome=nome)
				wx.CallAfter(lambda: self and self._mostrar(SimulacaoDialog(self, titulo, lin.LinhaComparacaoUnica(resultado))))
		self.s.comparar_posicao(item["id"], fim)

	def _fechar(self, evento):
		self.relogio.Stop()
		for lista in self.listas.values():
			lista.parar()
		self.s.ao_mudar, self.s.vizinhanca, self.s.aba = None, lambda: [], ""
		self.s.alertas.em_edicao, self.s.periodos.comparando, self.s.carteira.em_operacao = None, [], None
		self.s.dados.gravar()
		self.Destroy()
