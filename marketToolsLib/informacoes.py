# -*- coding: utf-8 -*-
# As informacoes que se leem com a seta para a direita: nomes, ordem e quais aparecem.

import addonHandler
addonHandler.initTranslation()

# A linha curta nao muda de lugar nem se esconde; a fonte pode mudar de lugar, mas nao se esconde.
PRIMEIRA, FONTE = "curta", "fonte"

# (codigo, aparece por padrao, nome). As da 0.3 comecam escondidas, para a tela simples
# continuar igual para quem nao mexer em nada.
_PADRAO = [
	("curta", True, _("price and 24 hours")),
	("var1h", False, _("in 1 hour")),
	("var7", True, _("in 7 days")),
	("var30", False, _("in 30 days")),
	("var90", False, _("in 90 days")),
	("var365", False, _("in 1 year")),
	("media20", False, _("20-day average")),
	("media50", False, _("50-day average")),
	("media200", False, _("200-day average")),
	("max24", True, _("high in 24 hours")),
	("min24", True, _("low in 24 hours")),
	("volume", True, _("volume in 24 hours")),
	("valor_mercado", True, _("market cap, according to CoinGecko")),
	("posicao", True, _("CoinGecko ranking position")),
	("fonte", True, _("source")),
]
NOMES = {codigo: nome for codigo, _visivel, nome in _PADRAO}
CODIGOS = [codigo for codigo, _visivel, _nome in _PADRAO]


def padrao():
	return [[codigo, visivel] for codigo, visivel, _nome in _PADRAO]


def normalizar(lista):
	"""Lista valida a partir do que estava em disco: sem codigos estranhos ou repetidos, com os
	que faltam no lugar padrao, a linha curta em primeiro e a fonte visivel."""
	saida, vistos = [], set()
	for i in lista if isinstance(lista, list) else []:
		if isinstance(i, (list, tuple)) and len(i) == 2 and i[0] in CODIGOS and i[0] not in vistos:
			vistos.add(i[0])
			saida.append([i[0], i[1] is True])
	if not saida:
		return padrao()
	for n, (codigo, visivel) in enumerate(padrao()):
		if codigo not in vistos:
			# Uma informacao nova entra depois da que vem antes dela no padrao.
			antes = [i[0] for i in saida]
			onde = next((antes.index(c) + 1 for c in reversed(CODIGOS[:n]) if c in antes), 0)
			saida.insert(onde, [codigo, visivel])
	saida.sort(key=lambda i: i[0] != PRIMEIRA)
	for i in saida:
		if i[0] in (PRIMEIRA, FONTE):
			i[1] = True
	return saida
