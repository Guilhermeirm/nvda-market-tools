# -*- coding: utf-8 -*-
# O texto de cada linha. Cada classe tem `nome`, `chave`, `item` (ou None) e campos(),
# que devolve [(codigo, rotulo, valor)]. O primeiro campo e a linha curta, sem rotulo.

import addonHandler
addonHandler.initTranslation()

import datetime as dt
from decimal import Decimal

from . import alertas as ale
from . import calculos as calc
from . import fontes as fon
from . import informacoes as inf
from . import moedas
from . import numeros as num
from . import periodos as per
from . import servico as srv

_ESTADOS = {
	srv.CALCULANDO: _("calculating"),
	srv.NAO_CALCULADO: _("not calculated"),
	srv.INDISPONIVEL: _("not available"),
}


# O Banco Central informa o tipo do boletim em portugues.
_BOLETINS = {"abertura": _("opening bulletin"), "intermediário": _("intermediate bulletin"),
	"intermediario": _("intermediate bulletin"), "fechamento": _("closing bulletin"),
	"fechamento ptax": _("closing bulletin")}


def _variacao(v):
	return _ESTADOS[v] if isinstance(v, str) else num.variacao(v)


def _media(v, moeda):
	if isinstance(v, str):
		return _ESTADOS[v]
	valor, distancia = v
	if abs(distancia) < Decimal("0.05"):
		texto = _("{valor}, price equal to the average")
	elif distancia > 0:
		# Translators: a moving average. Example: "44,200 dollars, price 3.0% above"
		texto = _("{valor}, price {n}% above")
	else:
		texto = _("{valor}, price {n}% below")
	return texto.format(valor=num.preco(valor, moeda), n=num.numero(abs(distancia), 1))


def _ou_nada(valor, formato, moeda):
	if isinstance(valor, str):
		return _ESTADOS[valor]
	return _("not available") if valor is None else formato(valor, moeda)


class Linha:
	"""O que todas as linhas tem. As filhas mudam o que precisarem."""
	item = None      # a moeda, nas linhas que sao de uma moeda
	separador = ", " # entre o nome e a linha curta
	registro = None  # o alerta ou o disparo, na aba Acompanhamento
	pendente = False

	def preco(self):
		"""(valor, fonte) do preco atual, ou None. Serve para notar que ele mudou."""
		return None

	def fonte_de(self, codigo):
		"""Fonte e horario de uma informacao, em texto; vazio se nao se aplica."""
		return ""

	def falar_agora(self, codigo):
		"""Texto da barra de espaco: valor atual da informacao, com fonte e horario."""
		campos = self.campos()
		codigo, rotulo, valor = next((c for c in campos if c[0] == codigo), campos[0])
		texto = "%s, %s: %s" % (self.nome, rotulo, valor) if rotulo else texto_inicial(self, valor)
		fonte = "" if codigo == "fonte" else self.fonte_de(codigo)
		return "%s. %s" % (texto, fonte) if fonte else texto


def _consultada(fonte, quando, agora):
	return _("{fonte}, checked at {hora}").format(fonte=fonte, hora=num.momento(quando, agora))


class LinhaTexto(Linha):
	"""Uma linha que so informa, como "nenhum favorito ainda"."""

	def __init__(self, texto):
		self.nome, self.chave = texto, "texto"

	def campos(self):
		return [("curta", "", "")]


class LinhaCripto(Linha):
	"""Uma criptomoeda. E a mesma linha em Favoritos e em Criptos."""

	def __init__(self, servico, item):
		self._s, self.item, self._ficha = servico, item, servico.ficha
		self.nome = moedas.nome_falavel(item["nome"], item["sigla"], item["id"])
		self.chave = ("cripto", item["id"])

	@property
	def pendente(self):
		"""Ainda sem preco atual?"""
		c = self._ficha(self.item)["cotacao"]
		return c is None or c.salvo or c.velha(self._s.agora())

	def curta(self, f):
		c = f["cotacao"]
		if c is None:
			return _("price not available") if self._s.sem_resposta(self.item) else _("checking")
		texto = num.preco(c.valor, c.moeda)
		if c.salvo or c.velha(self._s.agora()):
			# Translators: an old price, spoken with its time. Example: "40,850 euros at 09:12"
			return _("{preco} at {hora}").format(preco=texto, hora=num.momento(c.momento, self._s.agora()))
		if f["var24"] is None or isinstance(f["var24"], str):
			return texto
		return "%s, %s" % (texto, num.variacao(f["var24"]))

	def preco(self):
		c = self._ficha(self.item)["cotacao"]
		return None if c is None or c.salvo or c.velha(self._s.agora()) else (c.valor, c.fonte)

	def fonte_de(self, codigo):
		f, agora = self._ficha(self.item), self._s.agora()
		if codigo in per.VARIACOES or codigo in per.MEDIAS:
			c = self._s.periodos.cotacao(self.item)
			return "" if c is None or isinstance(self._s.periodos.valor(self.item, codigo), str) else _consultada(
				"Kraken", c.momento, agora)
		if codigo in ("valor_mercado", "posicao"):
			return _consultada("CoinGecko", f["mercado_quando"], agora) if f["mercado_quando"] else ""
		if codigo == "var7":
			if isinstance(f["var7"], str):
				return ""
			if not f["cotacao"] or f["var7_fonte"] != f["cotacao"].fonte:
				return _consultada(f["var7_fonte"], f["var7_quando"], agora)
		return self._fonte(f) if f["cotacao"] else ""

	def _fonte(self, f):
		c = f["cotacao"]
		if c is None:
			return _("not available")
		hora = num.momento(c.momento, self._s.agora())
		if c.hora_da_consulta:
			partes = [_consultada(c.fonte, c.momento, self._s.agora())]
		else:
			partes = [_("{fonte}, price from {hora}").format(fonte=c.fonte, hora=hora)]
		if c.salvo:
			partes.append(_("last saved price"))
		elif c.cambio == "vivo":
			partes.append(_("value converted with the Kraken euro to dollar exchange rate"))
		elif c.cambio:
			partes.append(_("converted value: live crypto price, Frankfurter exchange rate of {data}").format(
				data=num.data(c.cambio)))
		return ", ".join(partes)

	def campos(self):
		"""So as informacoes que a pessoa escolheu, na ordem dela."""
		f = self._ficha(self.item)
		return [(c, "" if c == inf.PRIMEIRA else self._rotulo(c, f), self.valor(c, f))
			for c, visivel in self._s.dados.informacoes if visivel]

	@staticmethod
	def _rotulo(codigo, f):
		if f["na_kraken"] and codigo in ("max24", "min24", "volume"):
			return {"max24": _("high in 24 hours on Kraken"), "min24": _("low in 24 hours on Kraken"),
				"volume": _("volume in 24 hours on Kraken")}[codigo]
		return inf.NOMES[codigo]

	def valor(self, codigo, f=None):
		"""Uma informacao como texto, apareca ela na lista ou nao."""
		f, m = f or self._ficha(self.item), self._s.moeda
		if codigo == "curta":
			return self.curta(f)
		if codigo in per.VARIACOES:
			return _variacao(self._s.periodos.valor(self.item, codigo))
		if codigo in per.MEDIAS:
			return _media(self._s.periodos.valor(self.item, codigo), m)
		if codigo == "var7":
			return _variacao(f["var7"])
		if codigo in ("max24", "min24"):
			return _ou_nada(f[codigo], num.preco, m)
		if codigo == "volume":
			return _ou_nada(f["volume24"], num.grande, m)
		if codigo == "valor_mercado":
			return _ou_nada(f["valor_mercado"], num.grande, m)
		if codigo == "posicao":
			return str(f["posicao"] or _("not available"))
		return self._fonte_completa(f)

	def _fonte_completa(self, f):
		texto = self._fonte(f)
		if f["cotacao"] and f["var7_fonte"] not in ("", f["cotacao"].fonte) and not isinstance(f["var7"], str):
			texto += ", " + _("the 7 days are calculated with {fonte}").format(fonte=f["var7_fonte"])
		return texto


class LinhaMoeda(Linha):
	def __init__(self, servico, codigo):
		self._s, self._codigo = servico, codigo
		self.nome = moedas.NOMES[codigo]
		self.item = {"tipo": "moeda", "id": codigo, "sigla": codigo, "nome": self.nome}
		self.chave = ("moeda", codigo)

	@property
	def pendente(self):
		return self._s.ficha_moeda(self._codigo) is None

	def preco(self):
		c = self._s.ficha_moeda(self._codigo)
		return c and (c.valor, c.fonte)

	def fonte_de(self, codigo):
		# As datas ja fazem parte dos valores; aqui basta dizer de quem sao.
		if self.pendente:
			return ""
		return "" if codigo == "ptax" else dict((c, v) for c, _r, v in self.campos())["fonte"]

	def _ptax(self):
		padrao = self._s.moeda
		codigo = padrao if self._codigo == "BRL" else self._codigo
		if codigo not in fon.PTAX:
			return _("the add-on has no official rate for this currency")
		quando, p = self._s.ptax.get(codigo, (0, None))
		if not p:
			return _("not available") if self._s.erro_de("bcb") else _("checking")
		return _("1 {moeda} is worth {preco}, selling rate, {boletim}, {data} at {hora}, Brasília time").format(
			moeda=moedas.UNIDADES[codigo][0], preco=num.numero(p["venda"], 4) + " " + moedas.UNIDADES["BRL"][1],
			boletim=_BOLETINS.get(p["boletim"].lower(), _("bulletin {nome}").format(nome=p["boletim"])),
			data=num.data(p["data"]), hora=p["hora"])

	def campos(self):
		c, padrao = self._s.ficha_moeda(self._codigo), self._s.moeda
		if c is None:
			erro = self._s.erro_de("frankfurter")
			curta = inverso = fonte = _("not available") if erro else _("checking")
		elif self._codigo == padrao:
			curta, inverso = _("this is your default currency"), _("not applicable")
			fonte = _("not applicable")
		else:
			data = num.data(c.data)
			# Translators: value of a regular currency. Example: "0.9378 euros, reference rate of December 16"
			curta = _("{preco}, reference rate of {data}").format(preco=num.cambio(c.valor, padrao), data=data)
			inverso = num.cambio(1 / c.valor, self._codigo)
			fonte = _("Frankfurter, daily reference rate, not live, of {data}").format(data=data)
		return [
			("curta", "", curta),
			("inverso", _("1 {moeda} is worth").format(moeda=moedas.UNIDADES[padrao][0]), inverso),
			("ptax", _("official rate from the Central Bank of Brazil"), self._ptax()),
			("fonte", _("source"), fonte),
		]


class LinhaSaldo(Linha):
	"""Primeira linha da Carteira: o dinheiro ainda nao investido."""

	def __init__(self, servico):
		self._s = servico
		self.nome = _("Cash balance")
		self.chave = "saldo"

	def campos(self):
		return [("curta", "", num.preco(self._s.carteira.saldo(), self._s.moeda))]


class LinhaPosicao(Linha):
	"""Uma criptomoeda comprada na carteira de treino."""

	def __init__(self, servico, id_moeda, posicao):
		self._s, self._id, self.item, self.registro = servico, id_moeda, posicao["item"], posicao
		self.nome = moedas.nome_falavel(posicao["item"]["nome"], posicao["item"]["sigla"], posicao["item"]["id"])
		self.chave = ("posicao", id_moeda)

	@property
	def pendente(self):
		return self._valor() is None

	def _valor(self):
		return self._s.carteira.valor_posicao(self._id)

	def _quantidade_txt(self):
		return "%s %s" % (num.razao(self.registro["quantidade"]), self.item["sigla"])

	def _custo_txt(self):
		return num.preco(self.registro["custo"], self._s.moeda)

	def _preco_medio_txt(self):
		return num.preco(self.registro["custo"] / self.registro["quantidade"], self._s.moeda)

	def _valor_txt(self):
		valor = self._valor()
		if valor is None:
			return _("not available") if self._s.erro_de("kraken") else _("checking")
		return num.preco(valor, self._s.moeda)

	def _ganho_txt(self):
		valor = self._valor()
		if valor is None:
			return self._valor_txt()
		ganho = valor - self.registro["custo"]
		diferenca = (_("{valor} more than what you paid") if ganho >= 0 else _("{valor} less than what you paid")).format(
			valor=num.preco(abs(ganho), self._s.moeda))
		return "%s, %s" % (diferenca, num.variacao(calc.variacao(valor, self.registro["custo"])))

	def fonte_de(self, codigo):
		if codigo not in ("curta", "valor", "ganho") or self._valor() is None:
			return ""
		par = self._s.par(self.item)
		t = par and self._s.ticker.get(par[1])
		return _consultada("Kraken", t["consultado"], self._s.agora()) if t else ""

	def campos(self):
		quantidade = self._quantidade_txt()
		if self._valor() is None:
			curta = "%s, %s" % (quantidade, self._valor_txt())
		else:
			curta = _("{quantidade}, bought for {custo}, worth {valor} now, {ganho}").format(
				quantidade=quantidade, custo=self._custo_txt(), valor=self._valor_txt(), ganho=self._ganho_txt())
		return [
			("curta", "", curta),
			("quantidade", _("quantity"), quantidade),
			("custo", _("total paid"), self._custo_txt()),
			("preco_medio", _("average price paid"), self._preco_medio_txt()),
			("valor", _("worth now"), self._valor_txt()),
			("ganho", _("gain or loss"), self._ganho_txt()),
			("quando", _("bought at"), num.data(dt.datetime.fromtimestamp(self.registro["quando"]).date())),
		]


def texto_de_compra(nome, sigla, moeda, resultado):
	"""Mensagem falada depois de comprar."""
	return _("Bought {quantidade} {sigla} of {nome}, for {total}, at {preco} each.").format(
		quantidade=num.razao(resultado["quantidade"]), sigla=sigla, nome=nome,
		total=num.preco(resultado["total"], moeda), preco=num.preco(resultado["preco"], moeda))


def texto_de_venda(nome, sigla, moeda, resultado):
	"""Mensagem falada depois de vender."""
	ganho = resultado["ganho"]
	diferenca = (_("a gain of {valor}") if ganho >= 0 else _("a loss of {valor}")).format(
		valor=num.preco(abs(ganho), moeda))
	return _("Sold {quantidade} {sigla} of {nome}, for {total}, at {preco} each: {diferenca}.").format(
		quantidade=num.razao(resultado["quantidade"]), sigla=sigla, nome=nome,
		total=num.preco(resultado["total"], moeda), preco=num.preco(resultado["preco"], moeda), diferenca=diferenca)


class LinhaDia(Linha):
	"""Um dia, uma semana ou um mes do historico."""

	def __init__(self, dia, moeda, historico):
		self._d, self._m, self._h = dia, moeda, historico
		self._tipo = dia.get("tipo", "dia")
		self.nome = self._nome(dia)
		self.chave = ("dia", dia["dia"])

	def _nome(self, d):
		if self._tipo == "semana":
			# Translators: a week in the 90-day history. Example: "December 7 to December 13"
			nome = _("{inicio} to {fim}").format(inicio=num.data(d["dia"]), fim=num.data(d["fim"]))
			return _("this week, {semana}").format(semana=nome) if d["hoje"] else nome
		if self._tipo == "mes":
			nome = num.mes(d["dia"])
			if d["hoje"]:
				return _("{mes}, until now").format(mes=nome)
			return nome if d["inteiro"] else _("{mes}, from {data}").format(mes=nome, data=num.data(d["dia"]))
		if self._tipo == "trimestre":
			nome = num.trimestre(d["dia"])
			if d["hoje"]:
				return _("{trimestre}, until now").format(trimestre=nome)
			return nome if d["inteiro"] else _("{trimestre}, from {data}").format(trimestre=nome, data=num.data(d["dia"]))
		if self._tipo == "ano":
			nome = num.ano(d["dia"])
			if d["hoje"]:
				return _("{ano}, until now").format(ano=nome)
			return nome if d["inteiro"] else _("{ano}, from {data}").format(ano=nome, data=num.data(d["dia"]))
		return (_("today, {data}") if d["hoje"] else "{data}").format(data=num.data(d["dia"], semana=True))

	def fonte_de(self, codigo):
		return _consultada(self._h["fonte"], self._h["quando"], None)

	def _curta(self, preco, variacao):
		d = self._d
		if self._tipo == "semana":
			texto = _("now {preco}, {variacao} since the start of the week") if d["hoje"] else _(
				"closed at {preco}, {variacao} on the week")
		elif self._tipo == "mes":
			texto = _("now {preco}, {variacao} since the start of the month") if d["hoje"] else _(
				"closed at {preco}, {variacao} on the month")
		elif self._tipo == "trimestre":
			texto = _("now {preco}, {variacao} since the start of the quarter") if d["hoje"] else _(
				"closed at {preco}, {variacao} on the quarter")
		elif self._tipo == "ano":
			texto = _("now {preco}, {variacao} since the start of the year") if d["hoje"] else _(
				"closed at {preco}, {variacao} on the year")
		else:
			texto = _("now {preco}, {variacao} since the start of the day") if d["hoje"] else _(
				"closed at {preco}, {variacao} on the day")
		if self._tipo != "dia" and not d["inteiro"]:
			# O periodo comeca no meio desta semana ou deste mes.
			texto = _("{preco}, {variacao} since {data}")
		return texto.format(preco=preco, variacao=variacao, data=num.data(d["dia"]))

	def campos(self):
		d, m = self._d, self._m
		formato = num.cambio if self._h["moeda_comum"] else num.preco
		preco = formato(d["fechamento"], m)
		if "abertura" not in d:
			return [("curta", "", preco)]
		aprox = self._h["aproximado"]

		def com_data(valor, dia):
			texto = formato(valor, m)
			# Translators: highest or lowest price of a week or month, with its date
			return _("{preco}, on {data}").format(preco=texto, data=num.data(dia, semana=True)) if dia else texto
		campos = [
			("curta", "", self._curta(preco, num.variacao(calc.variacao(d["fechamento"], d["abertura"])))),
			("abertura", _("approximate open") if aprox else _("open"), formato(d["abertura"], m)),
			("maxima", _("approximate high") if aprox else _("high"), com_data(d["maxima"], d.get("dia_max"))),
			("minima", _("approximate low") if aprox else _("low"), com_data(d["minima"], d.get("dia_min"))),
		]
		return campos if self._h["moeda_comum"] else campos + [("volume", _("volume") if aprox else _("volume on Kraken"),
			_ou_nada(d["volume"], num.grande, m))]


def _criado(registro):
	return num.momento(registro["criado"], registro["criado"] + calc.DIA * 2)


class _LinhaDeAlerta(Linha):
	def __init__(self, servico, registro):
		self._s, self.registro = servico, registro
		self.nome = ale.nome_de(registro)

	def _valor(self):
		"""Preco atual na moeda do alerta, mesmo que a moeda padrao tenha mudado."""
		return self._s.alertas.valor_agora(self.registro)

	def _preco_atual(self, valor):
		if valor is not None:
			return ale.valor_txt(self.registro, valor)
		return _("not available") if self._s.erro_de("kraken") else _("checking")

	def fonte_de(self, codigo):
		par = self._s.alertas.par(self.registro)
		t = par and self._s.ticker.get(par[1])
		return _consultada("Kraken", t["consultado"], self._s.agora()) if (
			codigo in ("preco", "falta") and t and self._valor() is not None) else ""


class LinhaAlerta(_LinhaDeAlerta):
	def __init__(self, servico, alerta):
		super().__init__(servico, alerta)
		self.chave = ("alerta", alerta["id"])

	def _falta(self, valor):
		a = self.registro
		if valor is None:
			return self._preco_atual(None)
		if ale.cumpre(a, valor):
			return _("nothing, the price is already at the target")
		p = abs(calc.variacao(a["alvo"], valor))
		# Translators: distance to the target of an alert. Example: "1,200.00 dollars, 2.7%"
		return _("{valor}, {porcentagem}%").format(valor=num.preco(abs(a["alvo"] - valor), a["moeda"]),
			porcentagem=num.numero(p, 1 if p >= 1 else 2))

	def campos(self):
		a, valor = self.registro, self._valor()
		campos = [
			("curta", "", "%s, %s" % (ale.condicao_txt(a), self._s.alertas.estado(a))),
			("preco", _("current price"), self._preco_atual(valor)),
			("falta", _("distance to target"), self._falta(valor)),
			("repetir", _("when it goes off"), _("notifies you again if it happens again") if a["repetir"] else
				_("notifies you once and moves to the history")),
			("criado", _("created at"), _criado(a)),
		]
		if a.get("porcento"):
			campos.insert(3, ("partida", _("starting price"), ale.partida_txt(a)))
		aviso = self._s.alertas.aviso_de_cambio(a)
		return campos + ([("cambio", _("note"), aviso)] if aviso else [])


class LinhaDisparo(_LinhaDeAlerta):
	def __init__(self, servico, disparo):
		super().__init__(servico, disparo)
		self.chave = ("disparo", disparo["id"])
		# Se a pessoa estava na linha do alerta que acabou de disparar, continua nele.
		self.chave_antiga = ("alerta", disparo["alerta"])

	def campos(self):
		d = self.registro
		quando = ale.quando_txt(d, self._s.agora())
		valor = ale.valor_txt(d, d["valor"])
		if d["aproximado"]:
			valor = _("{valor}, approximate because of the exchange rate").format(valor=valor)
		return [
			("curta", "", _("{condicao}, went off {quando}").format(condicao=ale.condicao_txt(d), quando=quando)),
			("preco", _("current price"), self._preco_atual(self._valor())),
			("valor", _("price reached"), valor),
			("quando", _("time it went off"), quando + (
				", " + _("while the alerts were not running") if d["pausa"] else "")),
			("criado", _("created at"), _criado(d)),
		]


def fala_dos_alertas(servico):
	"""O texto do comando que fala os alertas ativos."""
	ligados = servico.alertas.ligados()
	pausados = len(servico.alertas.lista) - len(ligados)
	partes = [texto_inicial(LinhaAlerta(servico, a)) for a in ligados] or [_("No active alerts")]
	if pausados:
		partes.append(_("1 alert paused") if pausados == 1 else _("{n} alerts paused").format(n=pausados))
	return ". ".join(partes) + "."


NOMES_DOS_PERIODOS = {7: _("7 days"), 30: _("30 days"), 90: _("90 days"), 365: _("1 year"),
	per.DOIS_ANOS: _("2 years"), 1825: _("5 years"), per.TUDO: _("all available history")}


class LinhaComparacao(Linha):
	"""Uma informacao das duas moedas, lado a lado, na mesma moeda e no mesmo periodo."""
	separador = ": "
	CODIGOS = ("preco", "razao", "razao_inversa", "var1h", "var24", "var7", "var30", "var90", "var365", "max24", "min24",
		"valor_mercado", "posicao", "fonte")

	def __init__(self, servico, itens, codigo):
		self._s, self._codigo = servico, codigo
		self._linhas = [LinhaCripto(servico, i) for i in itens]
		self.nome = {"preco": _("price"), "razao": _("how much one is worth in the other"),
			"razao_inversa": _("the other way around"), "var24": _("in 24 hours")}.get(codigo) or inf.NOMES[codigo]
		self.chave = ("comparacao", codigo)

	def _precos(self):
		return [l.preco() for l in self._linhas]

	def _razao(self):
		a, b = self._linhas if self._codigo == "razao" else self._linhas[::-1]
		faltam = [l.nome for l in (a, b) if l.preco() is None]
		if faltam:
			return _("not available, the price of {nomes} is missing").format(nomes=", ".join(faltam))
		# Translators: value of one coin in another. Example: "1 Bitcoin is worth 34.0012 Ethereum"
		return _("1 {a} is worth {valor} {b}").format(a=a.nome, b=b.nome, valor=num.razao(a.preco()[0] / b.preco()[0]))

	def _de(self, l):
		f = self._s.ficha(l.item)
		if self._codigo == "preco":
			c = f["cotacao"]
			return l.curta(dict(f, var24=None)) if c else l.curta(f)
		if self._codigo == "var24":
			return _ESTADOS[srv.CALCULANDO] if f["var24"] is None else _variacao(f["var24"])
		return l.valor(self._codigo, f)

	@property
	def pendente(self):
		"""Enquanto um lado estiver calculando. Quando chegar, a lista fala a linha em foco."""
		espera = (_ESTADOS[srv.CALCULANDO], _("checking"))
		return not self._codigo.startswith("razao") and any(self._de(l) in espera for l in self._linhas)

	def campos(self):
		if self._codigo.startswith("razao"):
			return [("curta", "", self._razao())]
		ponte = ": " if self._codigo == "fonte" else " "
		juncao = ". " if self._codigo == "fonte" else ", "
		return [("curta", "", juncao.join(l.nome + ponte + self._de(l) for l in self._linhas))]


def resumo_do_historico(nome, h, moeda):
	"""O resumo em frase, primeira linha do historico."""
	dias, periodo = h["dias"], NOMES_DOS_PERIODOS[h["periodo"]]
	if h["sem_kraken"]:
		return _("Kraken does not have {nome}. For this coin, only the 7-day history is available.").format(nome=nome)
	if not dias:
		return _("There is no history available for {nome}.").format(nome=nome)
	partes = []
	if isinstance(h["var"], str):
		partes.append(_("Summary: the change of {nome} in {periodo} could not be calculated").format(
			nome=nome, periodo=periodo))
	else:
		partes.append(_("Summary: in {periodo}, {nome} {variacao}").format(nome=nome, periodo=periodo,
			variacao=num.variacao(h["var"])))
	if "maxima" in dias[0]:
		alto, baixo = max(dias, key=lambda d: d["maxima"]), min(dias, key=lambda d: d["minima"])
		a, b = "maxima", "minima"
	else:
		alto, baixo = max(dias, key=lambda d: d["fechamento"]), min(dias, key=lambda d: d["fechamento"])
		a = b = "fechamento"
	falar = num.cambio if h["moeda_comum"] else num.preco
	partes.append(_("The highest price in this history was {preco}, on {data}").format(
		preco=falar(alto[a], moeda), data=num.data(alto.get("dia_max", alto["dia"]), semana=True)))
	partes.append(_("The lowest was {preco}, on {data}").format(
		preco=falar(baixo[b], moeda), data=num.data(baixo.get("dia_min", baixo["dia"]), semana=True)))
	if h["aproximado"]:
		partes.append(_("Open, high and low are approximate, because CoinGecko reports only one price per hour; the "
			"volume for each day is not available"))
	if h["convertido"]:
		partes.append(_("Values converted with the exchange rate of each moment"))
	partes.append(_("Source: {fonte}").format(fonte=h["fonte"]))
	return ". ".join(partes) + "."


def _ganho_txt(r):
	"""O ganho ou a perda, igual nas duas simulacoes."""
	moeda = r["moeda"]
	ganho = r["resultado"] - r["investido"]
	diferenca = (_("{valor} more than you invested") if ganho >= 0 else _("{valor} less than you invested")).format(
		valor=num.preco(abs(ganho), moeda))
	return _("That is {diferenca}, {variacao}").format(diferenca=diferenca, variacao=num.variacao(
		calc.variacao(r["resultado"], r["investido"])))


def _queda_txt(r):
	"""A pior queda ao longo do caminho, igual nas duas simulacoes."""
	if r["pior_queda"] < 0:
		return _("The worst drop along the way was {queda}%").format(queda=num.numero(abs(r["pior_queda"]), 1))
	return _("The price never dropped below what you would have paid")


def texto_da_simulacao(r):
	"""O resultado de "E se eu tivesse comprado?", em frases."""
	moeda = r["moeda"]
	partes = [
		_("Simulation with {nome}'s real past prices. It does not predict the future and does not include "
			"taxes").format(nome=r["nome"]),
		_("If you had invested {investido} on {data} and sold everything now, you would have {resultado}").format(
			investido=num.preco(r["investido"], moeda), data=num.data(r["data_compra"]),
			resultado=num.preco(r["resultado"], moeda)),
		_ganho_txt(r), _queda_txt(r),
	]
	return ". ".join(partes) + "."


def texto_da_simulacao_mensal(r):
	"""O resultado de "Simular compras mensais", em frases."""
	moeda = r["moeda"]
	partes = [
		_("Simulation with {nome}'s real past prices, investing {mensal} on the first day of each month since "
			"{data}, in {compras} purchases. It does not predict the future and does not include taxes").format(
			nome=r["nome"], mensal=num.preco(r["mensal"], moeda), data=num.data(r["data_compra"]), compras=r["compras"]),
		_("You would have invested {investido} in total and, selling everything now, you would have "
			"{resultado}").format(investido=num.preco(r["investido"], moeda), resultado=num.preco(r["resultado"], moeda)),
		_("The average price paid was {preco}").format(preco=num.preco(r["preco_medio"], moeda)),
		_ganho_txt(r), _queda_txt(r),
	]
	return ". ".join(partes) + "."


class LinhaSimulacao(Linha):
	"""O resultado de "E se eu tivesse comprado?", numa lista navegavel: a linha curta fala
	tudo, em frases, e cada numero fica tambem em um campo separado, para ouvir de novo."""

	def __init__(self, r):
		self._r = r
		self.nome, self.chave = r["nome"], "simulacao"

	def campos(self):
		r, moeda = self._r, self._r["moeda"]
		return [
			("curta", "", texto_da_simulacao(r)),
			("investido", _("amount invested"), num.preco(r["investido"], moeda)),
			("data_compra", _("purchase date"), num.data(r["data_compra"])),
			("preco_compra", _("price then"), num.preco(r["preco_compra"], moeda)),
			("preco_venda", _("price now"), num.preco(r["preco_venda"], moeda)),
			("resultado", _("would be worth now"), num.preco(r["resultado"], moeda)),
			("ganho", _("gain or loss"), _ganho_txt(r)),
			("pior_queda", _("worst drop"), _queda_txt(r)),
		]


class LinhaSimulacaoMensal(Linha):
	"""O resultado de "Simular compras mensais", numa lista navegavel, do mesmo jeito que
	LinhaSimulacao."""

	def __init__(self, r):
		self._r = r
		self.nome, self.chave = r["nome"], "simulacao_mensal"

	def campos(self):
		r, moeda = self._r, self._r["moeda"]
		return [
			("curta", "", texto_da_simulacao_mensal(r)),
			("mensal", _("monthly amount"), num.preco(r["mensal"], moeda)),
			("compras", _("number of purchases"), str(r["compras"])),
			("data_compra", _("first purchase date"), num.data(r["data_compra"])),
			("investido", _("amount invested"), num.preco(r["investido"], moeda)),
			("preco_medio", _("average price paid"), num.preco(r["preco_medio"], moeda)),
			("preco_venda", _("price now"), num.preco(r["preco_venda"], moeda)),
			("resultado", _("would be worth now"), num.preco(r["resultado"], moeda)),
			("ganho", _("gain or loss"), _ganho_txt(r)),
			("pior_queda", _("worst drop"), _queda_txt(r)),
		]


def _diferenca_txt(r):
	"""Quanto a posicao real ficou de diferenca da compra unica hipotetica."""
	diferenca = r["valor_real"] - r["resultado_hipotetico"]
	frase = (_("{valor} more than a single purchase on {data} would be worth now") if diferenca >= 0
		else _("{valor} less than a single purchase on {data} would be worth now")).format(
		valor=num.preco(abs(diferenca), r["moeda"]), data=num.data(r["quando"]))
	return _("That is {diferenca}").format(diferenca=frase)


def texto_da_comparacao(r):
	"""O resultado de "Comparar com uma compra unica", em frases."""
	moeda = r["moeda"]
	partes = [
		_("Comparing with {nome}'s real past prices. It does not predict the future and does not include "
			"taxes").format(nome=r["nome"]),
		_("If you had invested the same {custo}, all at once, on {data}, at {preco} each, you would have "
			"{resultado} now").format(custo=num.preco(r["custo"], moeda), data=num.data(r["quando"]),
			preco=num.preco(r["preco_na_data"], moeda), resultado=num.preco(r["resultado_hipotetico"], moeda)),
		_("Buying little by little, your real position is worth {valor} now").format(
			valor=num.preco(r["valor_real"], moeda)),
		_diferenca_txt(r),
	]
	return ". ".join(partes) + "."


class LinhaComparacaoUnica(Linha):
	"""O resultado de "Comparar com uma compra unica", numa posicao da carteira de treino."""

	def __init__(self, r):
		self._r = r
		self.nome, self.chave = r["nome"], "comparacao_unica"

	def campos(self):
		r, moeda = self._r, self._r["moeda"]
		return [
			("curta", "", texto_da_comparacao(r)),
			("quando", _("bought at"), num.data(r["quando"])),
			("custo", _("total paid"), num.preco(r["custo"], moeda)),
			("preco_na_data", _("price then"), num.preco(r["preco_na_data"], moeda)),
			("preco_agora", _("price now"), num.preco(r["preco_agora"], moeda)),
			("resultado_hipotetico", _("worth now, as a single purchase"), num.preco(r["resultado_hipotetico"], moeda)),
			("valor_real", _("worth now"), num.preco(r["valor_real"], moeda)),
			("diferenca", _("difference"), _diferenca_txt(r)),
		]


def texto_inicial(linha, valor=None):
	"""Nome e linha curta juntos."""
	valor = linha.campos()[0][2] if valor is None else valor
	return linha.nome + linha.separador + valor if valor else linha.nome


def texto_completo(linha):
	"""A linha curta e tudo o que esta para a direita. E o que se copia."""
	return "\n".join([texto_inicial(linha)] + ["%s: %s" % (r, v) for _c, r, v in linha.campos()[1:]])


def fala_dos_favoritos(servico, erro=None):
	"""O texto do atalho que fala os favoritos sem abrir nada."""
	if not servico.favoritos:
		return _("No favorites yet. Open Market Tools and press Enter on a coin to add it.")
	linhas = [linha_de(servico, f) for f in servico.favoritos]
	texto = ". ".join(texto_inicial(l) for l in linhas) + "."
	if erro is not None and any(l.pendente for l in linhas):
		texto = _("I could not update everything.") + " " + texto
	return texto


def linha_de(servico, favorito):
	if favorito["tipo"] == "moeda":
		return LinhaMoeda(servico, favorito["id"])
	return LinhaCripto(servico, favorito)
