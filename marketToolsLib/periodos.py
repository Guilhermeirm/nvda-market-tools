# -*- coding: utf-8 -*-
# Variacoes de 1 hora a 1 ano, medias moveis e historicos longos. Roda na thread principal,
# como o servico; so as consultas vao para a fila.
#
# Cada periodo usa a vela mais curta que o cobre inteiro, porque a Kraken devolve 720:
#   1 hora          velas de 1 minuto  (12 horas)
#   30 e 90 dias    velas de 4 horas   (120 dias; as de 1 hora terminam um pouco antes dos 30)
#   1 ano, 2 anos e medias  velas de 1 dia     (quase 2 anos)
#   5 anos e tudo   velas de 1 semana  (bem mais que 5 anos, so com a Kraken)
#
# O preco novo e sempre o da Kraken, e o antigo vem convertido com o cambio da data dele.
# 2, 5 anos e tudo sao so para quem tem par na Kraken e nao em reais: a Frankfurter nao
# cobre tanto tempo.

import datetime as dt
from decimal import Decimal

from . import calculos as calc
from . import fontes as fon
from . import informacoes as inf

VARIACOES = {"var1h": (calc.HORA, 1), "var30": (30 * calc.DIA, 240), "var90": (90 * calc.DIA, 240),
	"var365": (365 * calc.DIA, 1440)}
MEDIAS = {"media20": 20, "media50": 50, "media200": 200}
# Sem negocios, vale o ultimo preco, mas so ate este tempo depois da vela.
TOLERANCIA = {1: 1800, 240: calc.DIA, 1440: 2 * calc.DIA, 10080: 2 * calc.DIA}
DIAS_DE_CAMBIO = 400  # serie da Frankfurter que cobre 1 ano e a media de 200 dias
TUDO = 9999  # maior que qualquer periodo real: pede tudo o que a Kraken tiver
# As 720 velas diarias da Kraken cobrem pouco menos de 720 dias inteiros, dependendo da hora
# do pedido; 700 fica com folga dentro da janela e e chamado de "2 anos" na tela.
DOIS_ANOS = 700
PERIODOS = (7, 30, 90, 365, DOIS_ANOS, 1825, TUDO)
# So os periodos onde cabe mais de uma compra, para "Simular compras mensais".
PERIODOS_MENSAIS = (90, 365, DOIS_ANOS, 1825, TUDO)
VAR_DO_PERIODO = {30: "var30", 90: "var90", 365: "var365"}
# Velas que o historico de cada periodo longo usa, para pedir e para agrupar. A primeira
# de cada tupla e a do agrupamento; as outras so entram quando sobra uma conta rapida (var30,
# var90, var365) que usa um intervalo diferente.
INTERVALOS_DO_HISTORICO = {30: (240,), 90: (1440, 240), 365: (1440,), DOIS_ANOS: (1440,), 1825: (10080,),
	TUDO: (10080,)}
AGRUPAMENTO_DO_PERIODO = {90: (calc.segunda_feira, "semana"), 365: (calc.primeiro_do_mes, "mes"),
	DOIS_ANOS: (calc.primeiro_do_mes, "mes"), 1825: (calc.primeiro_do_trimestre, "trimestre"),
	TUDO: (calc.primeiro_do_ano, "ano")}
PERTO = 5  # moedas em volta da que esta em foco, que recebem tudo primeiro


def intervalo_de(codigo):
	return 1440 if codigo in MEDIAS else VARIACOES[codigo][1]


def enxugar(velas, intervalo, agora):
	"""So o que as contas usam. 1 minuto e 4 horas pesariam em cem moedas ao mesmo tempo, por
	isso cortam mais; 1 dia e 1 semana a Kraken ja limita em 720, e servem o historico de 2, 5
	anos e tudo, que precisa de tudo o que vier."""
	if intervalo == 1:
		return [v for v in velas if v[0] >= agora - 2 * calc.HORA]
	if intervalo == 240:
		return [v for v in velas if any((d - 3) * calc.DIA <= agora - v[0] <= (d + 2) * calc.DIA for d in (30, 90))]
	return velas


class Periodos:
	def __init__(self, servico):
		self._s = servico
		self.longas = {}      # (pedido do par, intervalo) -> (momento, velas)
		self._medias = {}     # (pedido, moeda, quantos dias) -> (versao dos dados, media)
		self.comparando = []  # as duas moedas da janela de comparar, se estiver aberta

	# ---- O que aparece e o que falta ----

	def visiveis(self):
		"""Informacoes novas que a pessoa escolheu mostrar."""
		return [c for c, visivel in self._s.dados.informacoes if visivel and (c in VARIACOES or c in MEDIAS)]

	def _idade(self, chave):
		return self._s.agora() - self.longas[chave][0] if chave in self.longas else float("inf")

	def valida(self, pedido, intervalo):
		"""As velas guardadas ainda servem sem pedir de novo?"""
		chave = (pedido, intervalo)
		idade = self._idade(chave)
		if not 0 <= idade < float("inf"):
			return False
		if not self.longas[chave][1]:
			return idade < calc.HORA  # a Kraken nao tinha; tenta de novo mais tarde
		if intervalo == 1:
			return idade < 3000       # o preco de 1 hora atras ainda esta dentro delas
		if intervalo == 240:
			return idade < calc.DIA / 2
		return self.longas[chave][0] // calc.DIA == self._s.agora() // calc.DIA  # fecha um dia por dia

	def _faltas(self, item, codigos):
		"""[(pedido, intervalo)] que estas informacoes precisam e nao estao guardados."""
		par = self._s.par(item)
		if not par:
			return []
		saida = []
		for intervalo in dict.fromkeys(map(intervalo_de, codigos)):
			pedidos = [par[2]] + ([fon.Kraken.EURUSD[0]] if self._s.cambio_kraken(par[0]) else [])
			saida += [(p, intervalo) for p in pedidos if not self.valida(p, intervalo)]
		if saida and par[0] != self._s.moeda and self._s.moeda == "BRL":
			self._s.alongar_series(DIAS_DE_CAMBIO)
		return saida

	def pedido(self, par, intervalo, prio):
		"""Um pedido para servico._juntar."""
		def guardar(r):
			self.longas[(par, intervalo)] = (self._s.agora(), enxugar(r, intervalo, self._s.agora()))

		def pedir(fim):
			def terminou(erro):
				if erro is not None and erro.tipo in ("inexistente", "resposta"):
					self.longas[(par, intervalo)] = (self._s.agora(), [])
				fim(erro)
			self._s.pedir_velas(par, intervalo, prio, guardar, terminou)
		return pedir

	def continuar(self, itens, horas):
		"""Pede UMA coisa por vez, sempre a mais util. `itens` vem da moeda em foco para longe;
		`horas` diz se esta aba precisa tambem das velas de 1 hora, usadas em 24 horas e 7 dias."""
		if self._s.pedindo_velas():
			return
		codigos, todos = self.visiveis(), list(VARIACOES)
		for item in self.comparando:
			if self._s.pedir_horas(item) or self._pedir_falta(item, todos):
				return
		for item in itens[:PERTO]:
			if horas and self._s.pedir_horas(item) or self._pedir_falta(item, codigos):
				return
		if horas and any(map(self._s.pedir_horas, itens)):  # any() para no primeiro pedido
			return
		if codigos:
			any(self._pedir_falta(item, codigos) for item in itens)

	def _pedir_falta(self, item, codigos):
		return any(self._s.fundo_de_velas((p, i), self.pedido(p, i, self._s.FUNDO)) for p, i in self._faltas(item, codigos))

	# ---- Contas ----

	def _velas(self, pedido, intervalo, hoje=False):
		"""Velas guardadas, ou o estado: ainda vem, ou nao ha."""
		chave = (pedido, intervalo)
		if chave not in self.longas or (intervalo == 1 or hoje) and self.longas[chave][1] and not self.valida(*chave):
			return self._s.CALCULANDO
		return self.longas[chave][1] or self._s.INDISPONIVEL

	def _cambio_pronto(self, par, quando):
		"""None se o cambio em reais daquela data ja pode ser consultado, ou o estado."""
		s = self._s
		if par[0] == s.moeda or s.cambio_kraken(par[0]) or s.series_cobrem(quando):
			return None
		s.alongar_series(DIAS_DE_CAMBIO)
		return s.INDISPONIVEL if s.erro_de("frankfurter") else s.CALCULANDO

	def _antigo(self, par, quando, intervalo):
		"""Preco daquele momento na moeda padrao, com o cambio daquele momento, ou um estado."""
		s = self._s
		velas = self._velas(par[2], intervalo)
		estado = self._cambio_pronto(par, quando)
		if isinstance(velas, str) or estado:
			return velas if isinstance(velas, str) else estado
		passo, tolerancia = intervalo * 60, TOLERANCIA[intervalo]
		valor = calc.no_passado(velas, quando, passo, tolerancia)
		if valor is None:
			return s.INDISPONIVEL
		if s.cambio_kraken(par[0]):
			euro = self._velas(fon.Kraken.EURUSD[0], intervalo)
			if isinstance(euro, str):
				return euro
			taxa = calc.no_passado(euro, quando, passo, tolerancia)
			fator = taxa and (1 / taxa if par[0] == "USD" else taxa)
		else:
			fator = s.fator_em(par[0], quando)
		return valor * fator if fator else s.INDISPONIVEL

	def cotacao(self, item):
		"""Preco novo da Kraken, ou None."""
		par = self._s.par(item)
		return self._cotacao_par(par) if par else None

	def _cotacao_par(self, par):
		c = self._s.cotacao_kraken(None, par)
		return None if c is None or c.velha(self._s.agora()) else c

	def valor(self, item, codigo):
		"""Variacao em %, (media, distancia do preco em %) ou um estado."""
		s, par = self._s, self._s.par(item)
		if not par:
			return s.INDISPONIVEL
		c = self.cotacao(item)
		if c is None:
			return s.INDISPONIVEL if s.erro_de("kraken") else s.CALCULANDO
		if codigo in MEDIAS:
			media = self._media(par, MEDIAS[codigo])
			return media if isinstance(media, str) else (media, calc.variacao(c.valor, media))
		segundos, intervalo = VARIACOES[codigo]
		antigo = self._antigo(par, c.momento - segundos, intervalo)
		return antigo if isinstance(antigo, str) else calc.variacao(c.valor, antigo)

	def _media(self, par, quantos):
		s = self._s
		velas = self._velas(par[2], 1440, hoje=True)
		euro = self._velas(fon.Kraken.EURUSD[0], 1440, hoje=True) if s.cambio_kraken(par[0]) else []
		estado = self._cambio_pronto(par, s.agora() - (quantos + 1) * calc.DIA)
		for x in (velas, euro, estado):
			if isinstance(x, str):
				return x
		versao = (self.longas[(par[2], 1440)][0], self._idade_do_euro(), s.series and s.series[0])
		chave = (par[2], s.moeda, quantos)
		if self._medias.get(chave, (None,))[0] != versao:
			dias = calc.dias_encerrados(velas, quantos, s.agora())
			fechos = [f and f[1] * v[4] for v, f in ((v, self._fatores(par[0], v, euro)) for v in dias or [])]
			media = sum(fechos) / quantos if fechos and all(fechos) else s.INDISPONIVEL
			self._medias[chave] = (versao, media)
		return self._medias[chave][1]

	def _idade_do_euro(self):
		return self.longas.get((fon.Kraken.EURUSD[0], 1440), (0,))[0]

	def _fatores(self, cota, vela, euro):
		"""Cambio na abertura e no fechamento de um dia, ou None."""
		s = self._s
		if cota == s.moeda:
			return Decimal(1), Decimal(1)
		if s.cambio_kraken(cota):
			e = next(iter(calc.desde(euro, vela[0])[:1]), None)
			if e is None or e[0] != vela[0]:
				return None
			return (1 / e[1], 1 / e[4]) if cota == "USD" else (e[1], e[4])
		f = s.fator_em(cota, min(vela[0] + calc.DIA - 1, s.agora()))
		return f and (f, f)

	# ---- Historicos de 30 dias a tudo ----

	def passos_do_historico(self, par, periodo):
		"""Pedidos que faltam para o historico, com a pressa de quem a pessoa esta esperando."""
		pedidos = [par[2]] + ([fon.Kraken.EURUSD[0]] if self._s.cambio_kraken(par[0]) else [])
		intervalos = INTERVALOS_DO_HISTORICO[periodo]
		return [self.pedido(p, i, self._s.USUARIO) for i in intervalos for p in pedidos if not self.valida(p, i)]

	def linhas_do_historico(self, par, periodo):
		"""90 dias por semana, 1 e 2 anos por mes, 5 anos por trimestre e tudo por ano, com os
		dias da Kraken, que seguem o horario UTC."""
		dias, hoje, _cortado = self._dias_do_periodo(par, periodo)
		return [] if dias is None else agrupar_por_periodo(dias, periodo, hoje)

	def dias_por_mes(self, par, periodo):
		"""Os mesmos dias de linhas_do_historico, sempre agrupados por mes, mesmo quando o
		historico normal desse periodo agrupa por semana, trimestre ou ano: para as compras
		mensais, uma por mes, do mais novo para o mais antigo. Se o periodo pedido cortou uma
		moeda mais velha no meio de um mes, esse primeiro mes incompleto nao vira compra: ele
		so seria comprado no dia 1, que fica fora do periodo. Moeda mais nova que o periodo e
		diferente: ai o comeco incompleto e o unico que existe, e conta."""
		dias, hoje, cortado = self._dias_do_periodo(par, periodo)
		if dias is None:
			return []
		meses = calc.agrupar(dias, calc.primeiro_do_mes, hoje, "mes")
		if cortado and meses and not meses[-1]["inteiro"]:
			meses = meses[:-1]
		return meses

	def _dias_do_periodo(self, par, periodo):
		"""(dias, hoje, cortado) com o cambio ja aplicado, ou (None, None, None) se faltar algo.
		`cortado` diz se havia vela de antes do inicio do periodo, ou seja, se o primeiro dia de
		`dias` e so o comeco do periodo, e nao o comeco de verdade dos dados da moeda."""
		s, agora = self._s, self._s.agora()
		intervalo = INTERVALOS_DO_HISTORICO[periodo][0]
		velas = self._velas(par[2], intervalo)
		euro = self._velas(fon.Kraken.EURUSD[0], intervalo) if s.cambio_kraken(par[0]) else []
		if isinstance(velas, str) or isinstance(euro, str):
			return None, None, None
		hoje = int(agora) // calc.DIA * calc.DIA
		inicio = 0 if periodo == TUDO else hoje - (periodo - 1) * calc.DIA
		dias = []
		for v in calc.desde(velas, inicio):
			f = self._fatores(par[0], v, euro)
			if f is None:
				return None, None, None
			c = calc.converter_dia(v, *f)
			dias.append((dt.datetime.fromtimestamp(v[0], fon.UTC).date(),) + c[1:])
		cortado = any(v[0] < inicio for v in velas)
		return dias, dt.datetime.fromtimestamp(agora, fon.UTC).date(), cortado

	def variacao_historico(self, par, periodo):
		"""Variacao exata de 2 ou 5 anos: o preco de agora contra o de ha `periodo` dias.
		Nao serve para "tudo", que nao tem um numero de dias fixo."""
		s = self._s
		c = self._cotacao_par(par)
		if c is None:
			return s.INDISPONIVEL if s.erro_de("kraken") else s.CALCULANDO
		intervalo = INTERVALOS_DO_HISTORICO[periodo][0]
		antigo = self._antigo(par, c.momento - periodo * calc.DIA, intervalo)
		return antigo if isinstance(antigo, str) else calc.variacao(c.valor, antigo)


def agrupar_por_periodo(dias, periodo, hoje):
	grupo, tipo = AGRUPAMENTO_DO_PERIODO[periodo]
	return calc.agrupar(dias, grupo, hoje, tipo)


assert set(VARIACOES) | set(MEDIAS) <= set(inf.CODIGOS)
