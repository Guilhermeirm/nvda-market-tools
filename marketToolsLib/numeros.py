# -*- coding: utf-8 -*-
# Numeros, precos e datas como texto falado, no formato do idioma do NVDA.
# Os valores chegam com precisao total: so aqui sao arredondados.

import addonHandler
addonHandler.initTranslation()

import datetime as dt
import re
import time
from decimal import Decimal, ROUND_HALF_UP

import languageHandler

from . import moedas

# Idiomas que escrevem 1.234,5. Os de ESPACO escrevem 1 234,5. Os outros, 1,234.5.
ESPACO = ("fr", "ru", "pl", "cs", "sk", "uk", "bg", "hu", "sv", "fi", "nb", "nn")
COM_VIRGULA = ("pt", "es", "de", "it", "tr", "nl", "ca", "gl", "da", "ro", "hr", "sr", "sl", "el", "vi", "id") + ESPACO
# O idioma dos TEXTOS, que pode nao ser o do NVDA: sem traducao, os textos saem em ingles, e
# os plurais precisam seguir o ingles. Ja o formato dos numeros segue o idioma do NVDA.
# Translators: the language code of this translation, such as es or pt. It chooses the plural rule.
IDIOMA_DOS_TEXTOS = _("en")


def _idioma():
	return (languageHandler.getLanguage() or "pt_BR").split("_")[0].lower()


def _separadores():
	"""(milhar, decimal)"""
	if _idioma() in ESPACO:
		return "\u00a0", ","
	return (".", ",") if _idioma() in COM_VIRGULA else (",", ".")


def separador_decimal():
	return _separadores()[1]


def _um(valor):
	"""Vale o singular? Em portugues o plural comeca em 2: "1,50 euro"."""
	return abs(valor) < 2 if IDIOMA_DOS_TEXTOS == "pt" else valor == 1


def numero(valor, casas=2, enxugar=False):
	"""`enxugar` tira zeros finais alem da segunda casa."""
	valor = Decimal(valor).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
	texto = "{:,f}".format(valor)
	if enxugar and casas > 2:
		inteiro, fracao = texto.split(".")
		texto = inteiro + "." + fracao.rstrip("0").ljust(2, "0")
	milhar, dec = _separadores()
	return texto.replace(",", "_").replace(".", dec).replace("_", milhar)


def _casas(valor):
	valor = abs(valor)
	if valor >= 10000:
		return 0
	if valor >= 1 or valor == 0:
		return 2
	return min(14, 3 - valor.adjusted())  # quatro algarismos que contam: 0,00001234


def _unidade(codigo, valor):
	singular, plural = moedas.UNIDADES[codigo]
	return singular if _um(valor) else plural


def preco(valor, codigo, minimo=0):
	"""`minimo`: casas a mostrar mesmo em valores grandes."""
	valor = Decimal(valor)
	casas = max(_casas(valor), minimo)
	return numero(valor, casas, enxugar=valor < 1) + " " + _unidade(codigo, round(valor, casas))


def casas_de(valor):
	"""Casas que o numero realmente tem; uma casa vira duas, como se escreve dinheiro."""
	casas = max(0, -Decimal(valor).normalize().as_tuple().exponent)
	return 2 if casas == 1 else min(casas, 14)


def exato(valor, codigo):
	"""Um valor digitado pela pessoa, sem arredondar: "46.000 dólares", "45.999,50 dólares"."""
	return numero(valor, casas_de(valor)) + " " + _unidade(codigo, valor)


def cambio(valor, codigo):
	"""Cotacao entre moedas comuns: ate quatro casas, porque centavos fazem diferenca."""
	valor = Decimal(valor)
	casas = 4 if 1 <= valor < 100 else _casas(valor)
	return numero(valor, casas, enxugar=valor < 100) + " " + _unidade(codigo, round(valor, casas))


def razao(valor):
	"""Quanto uma moeda vale em outra: seis algarismos que contam, sem zeros sobrando."""
	valor = Decimal(valor)
	return numero(valor, max(2, min(14, 5 - valor.adjusted())), enxugar=True)


def por_cento(valor):
	"""Uma porcentagem digitada pela pessoa: "5%", "2,5%"."""
	texto = format(Decimal(valor).normalize(), "f")
	return texto.replace(".", _separadores()[1]) + "%"


def grande(valor, codigo):
	"""Volumes e valores de mercado: "18,2 bilhoes de euros"."""
	valor = Decimal(valor)
	for piso, texto in (
			# Translators: very large amounts. The currency is plural. Example: "1.2 trillion euros".
			# If your language needs another form for the singular, write singular|plural.
			(Decimal(10) ** 12, _("{n} trillion {moeda}")),
			(Decimal(10) ** 9, _("{n} billion {moeda}")),
			(Decimal(10) ** 6, _("{n} million {moeda}"))):
		if valor >= piso:
			n = valor / piso
			formas = texto.split("|")
			return formas[0 if _um(n) else -1].format(n=numero(n, 1 if n < 100 else 0), moeda=moedas.UNIDADES[codigo][1])
	return preco(valor, codigo)


def variacao(valor):
	if abs(valor) < Decimal("0.05"):
		return _("unchanged")
	n = numero(abs(valor), 1)
	return (_("up {n}%") if valor > 0 else _("down {n}%")).format(n=n)


_MESES = [_("January"), _("February"), _("March"), _("April"), _("May"), _("June"), _("July"),
	_("August"), _("September"), _("October"), _("November"), _("December")]
_SEMANA = [_("Monday"), _("Tuesday"), _("Wednesday"), _("Thursday"), _("Friday"), _("Saturday"), _("Sunday")]


def data(dia, semana=False):
	"""Data falada. Aceita date ou texto AAAA-MM-DD."""
	if isinstance(dia, str):
		dia = dt.date.fromisoformat(dia)
	# Translators: a spoken date, for example "December 16"
	texto = _("{mes} {dia}").format(dia=dia.day, mes=_MESES[dia.month - 1])
	if dia.year != dt.date.today().year:
		# Translators: a date with the year, for example "December 16, 2025"
		texto = _("{data}, {ano}").format(data=texto, ano=dia.year)
	return "%s, %s" % (_SEMANA[dia.weekday()], texto) if semana else texto


def momento(segundos, agora=None):
	"""Hora local; com a data, se nao for de hoje."""
	m = dt.datetime.fromtimestamp(segundos)
	hora = m.strftime("%H:%M")
	if m.date() == dt.datetime.fromtimestamp(time.time() if agora is None else agora).date():
		return hora
	return _("{hora} on {data}").format(hora=hora, data=data(m.date()))


def mes(dia):
	# Translators: a month in the one-year history, for example "March 2026"
	return _("{mes} {ano}").format(mes=_MESES[dia.month - 1], ano=dia.year)


def trimestre(dia):
	inicio = (dia.month - 1) // 3 * 3
	# Translators: a quarter in the 5-year history, for example "January to March 2026"
	return _("{inicio} to {fim} {ano}").format(inicio=_MESES[inicio], fim=_MESES[inicio + 2], ano=dia.year)


def ano(dia):
	"""So o numero do ano: nao precisa de traducao."""
	return str(dia.year)


def ler(texto):
	"""Numero digitado pela pessoa, com ponto ou virgula. None se nao der para entender."""
	t = re.sub(r"\s", "", texto or "")
	if not re.fullmatch(r"[0-9.,]*[0-9][0-9.,]*", t):
		return None
	milhar, dec = _separadores()
	if "." in t and "," in t:
		dec = max(".,", key=t.rfind)
		milhar = "," if dec == "." else "."
	elif not re.fullmatch(r"[1-9][0-9]{0,2}(\%s[0-9]{3})+" % milhar, t):
		# Um separador so, que nao separa milhares: e o decimal.
		t, dec, milhar = t.replace(",", "."), ".", ""
	t = t.replace(milhar, "") if milhar else t
	if t.count(dec) > 1:
		return None
	return Decimal("0" + t.replace(dec, ".").rstrip("."))
