# -*- coding: utf-8 -*-
# Nomes das moedas, tabela de moedas conferidas e a conferencia de moedas novas.

import addonHandler
addonHandler.initTranslation()

import json
import os
import re
import unicodedata
from decimal import Decimal

MOEDAS_PADRAO = ("EUR", "USD", "BRL")

NOMES = {
	"USD": _("US dollar"), "EUR": _("Euro"), "BRL": _("Brazilian real"), "GBP": _("British pound"),
	"CAD": _("Canadian dollar"), "AUD": _("Australian dollar"), "MXN": _("Mexican peso"),
	"ARS": _("Argentine peso"), "COP": _("Colombian peso"), "CLP": _("Chilean peso"),
	"PEN": _("Peruvian sol"), "UYU": _("Uruguayan peso"),
}


def _no_meio(nome):
	"""Nome dentro de uma frase. Em ingles fica igual; em portugues e espanhol, em minuscula."""
	# "Canadian dollar" igual ao original quer dizer que os textos estao em ingles.
	return nome if nome in ("Canadian dollar", "Australian dollar", "Mexican peso", "Argentine peso",
		"Colombian peso", "Chilean peso", "Peruvian sol", "Uruguayan peso") else nome[:1].lower() + nome[1:]


# Singular e plural, como se fala depois de um numero.
UNIDADES = {
	"USD": (_("dollar"), _("dollars")), "EUR": (_("euro"), _("euros")), "BRL": (_("real"), _("reais")),
	"GBP": (_("pound"), _("pounds")),
	"CAD": (_no_meio(NOMES["CAD"]), _("Canadian dollars")), "AUD": (_no_meio(NOMES["AUD"]), _("Australian dollars")),
	"MXN": (_no_meio(NOMES["MXN"]), _("Mexican pesos")), "ARS": (_no_meio(NOMES["ARS"]), _("Argentine pesos")),
	"COP": (_no_meio(NOMES["COP"]), _("Colombian pesos")), "CLP": (_no_meio(NOMES["CLP"]), _("Chilean pesos")),
	"PEN": (_no_meio(NOMES["PEN"]), _("Peruvian soles")), "UYU": (_no_meio(NOMES["UYU"]), _("Uruguayan pesos")),
}

LIMITE = Decimal(5)  # diferenca maxima de preco, em %, para aceitar que e a mesma moeda


def carregar_tabela():
	"""{id da CoinGecko: {"EUR": {codigo, pedido}, "USD": {...}}}"""
	with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "moedas_conferidas.json"), encoding="utf-8") as f:
		return {m["id"]: m["kraken"] for m in json.load(f)["moedas"]}


def _latino(texto):
	letras = [c for c in texto if c.isalpha()]
	return all("LATIN" in unicodedata.name(c, "") for c in letras)


def nome_falavel(nome, sigla, id_moeda):
	"""Nome que a voz consegue ler: se tiver outro alfabeto, usa a parte em letras
	latinas, a sigla ou o id."""
	if _latino(nome):
		return nome
	parte = re.search(r"\(([^)]+)\)", nome)
	if parte and _latino(parte.group(1)):
		return parte.group(1)
	if _latino(sigla) and any(c.isalnum() for c in sigla):
		return sigla
	return id_moeda.replace("-", " ")


def conferir(sigla, precos_gecko, pares, precos_kraken):
	"""Diz se a moeda da CoinGecko e a mesma da Kraken. Devolve o dicionario dos pares ou None.

	So a sigla NAO basta: a LIT da CoinGecko e a da Kraken sao moedas diferentes. O preco
	precisa bater em todos os pares. Moedas que valem 1 dolar sao recusadas aqui, porque
	nelas o preco nao distingue uma da outra: so entram pela tabela, conferidas a mao."""
	dolar = precos_gecko.get("USD")
	if dolar and abs(dolar - 1) < Decimal("0.03"):
		return None
	achados = {}
	for cota in ("EUR", "USD"):
		if (sigla, cota) not in pares:
			continue
		codigo, pedido = pares[(sigla, cota)]
		p, certo = precos_kraken.get(codigo), precos_gecko.get(cota)
		if not p or not certo:
			continue
		if min(abs(v / certo - 1) * 100 for v in (p["ultimo"], p["meio"])) > LIMITE:
			return None
		achados[cota] = {"codigo": codigo, "pedido": pedido}
	return achados or None
