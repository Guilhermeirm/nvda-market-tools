# -*- coding: utf-8 -*-
# "O que e isto?": textos proprios, curtos e sem jargao. Nao recomendam comprar nem vender.

import addonHandler
addonHandler.initTranslation()

from . import moedas

_DOLAR = _("This is a stablecoin: it was made to always be worth about 1 dollar. People use it to keep or "
	"send value without the ups and downs of Bitcoin. The risk is that the company or system behind "
	"it fails and it stops being worth 1 dollar.")
_OURO = _("This is a digital coin tied to gold: each unit represents about 31 grams of gold stored by a "
	"company. Its price follows the price of gold, and it depends on trusting whoever stores it.")
_CORRETORA = _("This is the coin of a cryptocurrency exchange or of its group. It usually gives discounts and "
	"benefits to people who use the exchange. Its value depends heavily on the success of that "
	"company.")
_MEME = _("This is a meme coin: it started as an internet joke. Its price depends almost entirely on "
	"trends and enthusiasm, and it can soar or crash very quickly.")

CRIPTOS = {
	"bitcoin": _("This is the first cryptocurrency, created in 2009 by someone using the name Satoshi Nakamoto. "
		"It works without a bank and without an owner: thousands of computers check the transactions. "
		"Only 21 million units will ever exist, which is why many people compare it to gold."),
	"ethereum": _("This is the second best-known cryptocurrency, running since 2015. Besides digital money, its "
		"network runs programs called smart contracts. Many other coins and apps work on top of it."),
	"ripple": _("XRP was made to send money between countries quickly and cheaply. It is linked to the company "
		"Ripple, which works with banks and payment companies."),
	"solana": _("This is the coin of a network known for fast and very cheap transactions. Many apps and meme "
		"coins use it. The network has had some outages in the past."),
	"cardano": _("This is the coin of a network similar to Ethereum, developed on the basis of academic research."
		" Its symbol, ADA, honors Ada Lovelace, a programming pioneer."),
	"dogecoin": _("It started in 2013 as a joke, with the picture of a dog famous on the internet, and ended up "
		"among the largest. There is no limit on the number of units. Its price reacts strongly to "
		"trends and to comments by famous people."),
	"tron": _("This is the coin of the TRON network, widely used to send digital dollars, such as Tether, with"
		" low fees."),
	"chainlink": _("This is the coin of a service that brings real-world information, such as prices, into the "
		"programs that run on cryptocurrency networks."),
	"stellar": _("This is the coin of a network made to send money between countries with very small fees, "
		"including to people without a bank account."),
	"litecoin": _("It was created in 2011 from the Bitcoin code, with transactions confirmed faster. At most 84 "
		"million units will exist."),
	"bitcoin-cash": _("It was born in 2017 from a split of Bitcoin. The group that created it wanted larger and "
		"cheaper transactions for everyday use. It is not Bitcoin: they are different coins with "
		"different prices."),
	"ethereum-classic": _("This is the continuation of the original Ethereum network, after a split in 2016. It is not "
		"Ethereum: they are different coins with different prices."),
	"monero": _("This coin focuses on privacy: it hides who sent, who received and how much. For that reason "
		"some exchanges stopped offering it."),
	"zcash": _("This coin has optional privacy: people can choose to hide the details of a transaction."),
	"polkadot": _("This is the coin of a network created to connect several different networks so they can talk to"
		" each other."),
	"avalanche-2": _("This is the coin of a fast network that lets companies and projects create their own networks."),
	"cosmos": _("This is the coin of a project that helps different networks exchange information and value."),
	"near": _("This is the coin of a network for apps that tries to be simple to use and cheap."),
	"sui": _("This is the coin of a new network for apps, created by former employees of Meta, the owner of "
		"Facebook."),
	"hedera-hashgraph": _("This is the coin of a network aimed at companies, run by a council of large organizations."),
	"algorand": _("This is the coin of a network created by the professor and cryptographer Silvio Micali, made to"
		" be fast and use little energy."),
	"internet-computer": _("This is the coin of a network that wants to host websites and apps without the traditional "
		"server companies."),
	"uniswap": _("This is the coin of a service for swapping cryptocurrencies directly between people, without an"
		" exchange. Holders can vote on the project's decisions."),
	"aave": _("This is the coin of a cryptocurrency lending service that runs on programs, without a bank."),
	"pancakeswap-token": _("This is the coin of a service for swapping cryptocurrencies without an exchange, widely used on"
		" the BNB network."),
	"arbitrum": _("This is the coin of a helper network for Ethereum that makes transactions cheaper and faster."),
	"mantle": _("This is the coin of a helper network for Ethereum that makes transactions cheaper and faster."),
	"polygon-ecosystem-token": _("This is the coin of Polygon, a network linked to Ethereum with low fees. It replaced the old "
		"MATIC coin."),
	"worldcoin-wld": _("This is the coin of the World project, which identifies people by scanning their iris. The "
		"project has been questioned in several countries over privacy."),
	"render-token": _("This is the coin of a service where people rent out their computer's graphics card for image "
		"and artificial intelligence work."),
	"bittensor": _("This is the coin of a network that rewards computers for helping with artificial intelligence "
		"tasks."),
	"hyperliquid": _("This is the coin of a network used to trade cryptocurrencies, including high-risk bets on their"
		" future price."),
	"ondo-finance": _("This is the coin of a project that brings traditional investments, such as United States "
		"government bonds, to cryptocurrency networks."),
	"kaspa": _("This is a mined coin, like Bitcoin, that aims to confirm transactions in a few seconds."),
	"binancecoin": _("This is the coin linked to Binance, one of the largest exchanges in the world. It pays the fees"
		" of the BNB network and gives discounts on the exchange. Its value depends heavily on that "
		"company."),
	"quant-network": _("This is the coin of a project that connects bank and company systems to several cryptocurrency "
		"networks."),
	"ethena": _("This is the coin of the project that created the digital dollar USDe. It is not worth 1 dollar:"
		" its price goes up and down."),
	"pi-network": _("This is the coin of a project that became known for being obtained on a phone. It is disputed: "
		"many people question how it is distributed and what it is really worth."),
	"pump-fun": _("This is the coin of a website where anyone can create meme coins in minutes. Its price can "
		"change a lot and quickly."),
	"jupiter-exchange-solana": _("This is the coin of a service that looks for the best price to swap cryptocurrencies on the "
		"Solana network."),
	"nexo": _("This is the coin of a company that offers loans and returns on cryptocurrencies. Its value "
		"depends heavily on that company."),
	"sky": _("This is the voting coin of the Sky project, formerly called Maker, which created the digital "
		"dollars DAI and USDS. It is not worth 1 dollar: its price goes up and down."),
	"morpho": _("This is the coin of a cryptocurrency lending service that runs on programs, without a bank."),
	"injective-protocol": _("This is the coin of a network made for financial apps, such as swapping and trading "
		"cryptocurrencies."),
	"layerzero": _("This is the coin of a service that carries messages and value from one cryptocurrency network "
		"to another."),
	"shiba-inu": _MEME, "pepe": _MEME, "memecore": _("This is the coin of the MemeCore project, linked to meme coins. Its price can change a lot and "
		"quickly."),
	"crypto-com-chain": _CORRETORA, "okb": _CORRETORA, "bitget-token": _CORRETORA, "whitebit": _CORRETORA,
	"leo-token": _CORRETORA, "kucoin-shares": _CORRETORA, "gatechain-token": _CORRETORA,
	"pax-gold": _OURO, "tether-gold": _OURO,
	"euro-coin": _("This is a stablecoin made to always be worth about 1 euro. The risk is that the company behind "
		"it fails and it stops being worth 1 euro."),
	"tether": _DOLAR, "usd-coin": _DOLAR, "usds": _DOLAR, "ethena-usde": _DOLAR, "dai": _DOLAR, "ripple-usd": _DOLAR,
	"global-dollar": _DOLAR, "paypal-usd": _DOLAR, "usd1-wlfi": _DOLAR, "usdd": _DOLAR, "true-usd": _DOLAR, "sofiusd": _DOLAR,
}

MOEDAS = {
	"USD": _("This is the currency of the United States and the most used in trade between countries. Many "
		"world prices, such as oil and cryptocurrencies, are calculated in dollars."),
	"EUR": _("This is the currency of more than 20 European countries, such as Spain, Portugal, France and "
		"Germany."),
	"BRL": _("This has been the currency of Brazil since 1994."), "GBP": _("This is the currency of the United Kingdom."),
	"CAD": _("This is the currency of Canada. It is not the same as the US dollar."),
	"AUD": _("This is the currency of Australia. It is not the same as the US dollar."),
	"MXN": _("This is the currency of Mexico."), "ARS": _("This is the currency of Argentina."), "COP": _("This is the currency of Colombia."),
	"CLP": _("This is the currency of Chile."), "PEN": _("This is the currency of Peru."), "UYU": _("This is the currency of Uruguay."),
}

# Um termo para cada informacao que se le com a seta para a direita.
TERMOS = [
	("curta", _("Price and change"), _("The price is what one whole unit costs, but you can usually buy just a small piece. \"Up\" or "
		"\"down\" compares with the price 24 hours ago.")),
	("var7", _("Change in 7 days"), _("Compares the price now with the price 7 days ago, in the same currency. It helps you see "
		"whether today's change is only from today or comes from the whole week.")),
	(("var1h", "var30", "var90", "var365"), _("Change in 1 hour, 30 days, 90 days and 1 year"), _("The same calculation for other periods: the price now compared with the price at that time, in the "
		"same currency. Short periods show the mood of the moment; long ones show the bigger picture. A coin "
		"that is too new says not available.")),
	(("media20", "media50", "media200"), _("Moving average"), _("The average of the closing prices of the last 20, 50 or 200 days, without today. It smooths the "
		"daily ups and downs and shows whether the price now is above or below its usual level. It describes "
		"the past and does not predict the future.")),
	("max24", _("High in 24 hours"), _("The highest price in the last 24 hours.")),
	("min24", _("Low in 24 hours"), _("The lowest price in the last 24 hours. The further it is from the high, the more the coin "
		"swung.")),
	("volume", _("Volume in 24 hours"), _("How much money was traded in 24 hours. High volume means many people are buying and selling. "
		"With low volume, the price changes easily and it can be hard to sell. \"On Kraken\" counts only "
		"the trades made on that exchange.")),
	("valor_mercado", _("Market cap"), _("The price multiplied by all the units in circulation. It is used to compare the size of coins: "
		"a coin that costs 1 euro can be larger than one that costs 100 euros.")),
	("posicao", _("Ranking position"), _("The coin's place in the list by market cap. Number 1 is the largest. Being near the top does "
		"not mean it is a good deal.")),
	("fonte", _("Source and time"), _("Where the price came from and when. Different sources show slightly different prices, because "
		"each exchange has its own trades. \"Converted\" means the price came in another currency and was "
		"calculated with the exchange rate.")),
]
TERMOS_MOEDA = [
	("curta", _("Reference rate"), _("An average value calculated once per business day. It is not live. Currency exchange offices, "
		"banks and cards charge more, because they add fees.")),
	("inverso", _("The value the other way around"), _("How much of the other currency you get for one unit of your default currency.")),
	("ptax", _("Official rate, or PTAX"), _("The rate that the Central Bank of Brazil calculates on business days. It is used in contracts "
		"and taxes in Brazil. It exists only against the real.")),
	("fonte", _("Source"), _("Where the value came from and which day it is from. On weekends and holidays, the last business"
		" day applies.")),
]
GLOSSARIO = [
	(_("Cryptocurrency"), _("Digital money that does not depend on a bank. Transactions are checked by a network of "
		"computers.")),
	(_("Blockchain, or network"), _("The public record of all transactions, copied on many computers so that nobody can change the "
		"past alone.")),
]


def explicar(item, campo):
	"""Texto completo: a moeda, o termo da informacao atual e os outros termos."""
	cripto = item["tipo"] == "cripto"
	if cripto:
		sobre = CRIPTOS.get(item["id"]) or _("I do not have my own text about this coin yet. Be wary of little-known coins: find out who is "
			"behind them and whether they are easy to sell later.")
	else:
		sobre = MOEDAS[item["id"]]
	termos = TERMOS if cripto else TERMOS_MOEDA
	partes = ["%s, %s" % (moedas.nome_falavel(item["nome"], item["sigla"], item["id"]), item["sigla"]), sobre, ""]
	def e_o_atual(t):
		return campo == t[0] if isinstance(t[0], str) else campo in t[0]
	atual = [t for t in termos if e_o_atual(t)]
	outros = [t for t in termos if not e_o_atual(t)]
	if atual:
		partes += [_("The information you were on:"), "%s: %s" % atual[0][1:], ""]
	partes.append(_("Other terms:"))
	partes += ["%s: %s" % t[1:] for t in outros]
	if cripto:
		partes += ["%s: %s" % t for t in GLOSSARIO]
		partes += ["", _("Cryptocurrencies can lose a lot of value in a short time. This text explains; it does not "
			"recommend buying or selling.")]
	return "\n".join(partes)


# Credito sempre visivel, exigido pelos termos da CoinGecko. Marcas: nao se traduzem.
# Os termos de uso e a privacidade tambem: a secao 7.1 dos termos da API pede os dois. O mesmo
# texto esta nos manuais; um teste confere.
CREDITO_CURTO = "Powered by CoinGecko. Market Data: Kraken"
CREDITOS = "\n".join([
	"Powered by CoinGecko. https://www.coingecko.com",
	"Market Data: Kraken",
	_("Reference exchange rates: Frankfurter. https://frankfurter.dev"),
	_("Official rate for the Brazilian real: Central Bank of Brazil, PTAX, ODbL license."),
	_("The data is for information only. CoinGecko and the other sources are not responsible for "
		"financial decisions made with it, and they did not create and do not endorse this add-on."),
	"",
	_("Terms of use and disclaimer"),
	_("By using Market Tools you accept these terms. If you do not agree, do not use it."),
	_("The add-on only gives information. It is not financial, investment, legal or tax advice, and it "
		"does not recommend buying, selling or keeping anything."),
	_("Prices, changes, averages, history and alerts may be wrong, late, incomplete or unavailable. An "
		"alert may go off late or not at all. Check the value with your exchange or bank before making a "
		"decision."),
	_("Cryptocurrencies are very volatile, and you can lose all the money you put into them. Your "
		"decisions and their results are your responsibility."),
	_("The add-on is provided as is, without warranty of any kind. To the extent the law allows, the "
		"author is not liable for losses or damage caused by using it or by not being able to use it. "
		"Rights that the law does not let you give up still apply."),
	_("The CoinGecko API and its data belong to CoinGecko. By using this data you agree to respect the "
		"CoinGecko API terms: https://www.coingecko.com/en/api_terms. To the extent the law allows, "
		"CoinGecko has no liability to you. The author, and not CoinGecko, is responsible for this "
		"add-on, within the limits above."),
	_("The data is for your own information. Do not resell it, republish it or collect it in bulk "
		"without permission from the source."),
	_("These terms cover the information and the data services. They do not limit the rights that the "
		"GPL license gives you over the program code."),
	"",
	_("Privacy"),
	_("The add-on has no server and no account, and the author receives no data from you. Each source "
		"you use sees your IP address, as any website does, and what was requested from it. The settings, "
		"favorites, alerts and training wallet stay on your computer. The details are in the manual."),
])
