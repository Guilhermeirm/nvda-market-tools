# Market Tools for NVDA

[Português](README.pt-BR.md) | [Español](README.es.md)

Cryptocurrency and currency prices from the keyboard, for people who use the [NVDA](https://www.nvaccess.org/) screen reader.

Version 1.0.0, the first stable version.

**The add-on only gives information.** It is not financial advice, it does not buy or sell, prices may be wrong or late, and there is no warranty. Read the full terms in the add-on manual or in the "Sources and notices" button.

## What it does

- Favorites, the 100 largest cryptocurrencies, and search in all CoinGecko coins.
- One short line per coin: name, price and 24-hour change. The right arrow speaks the other information, one at a time.
- You choose which information appears and in what order: changes from 1 hour to 1 year, moving averages, high, low, volume, market cap and others.
- History of 7 days, 30 days, 90 days, 1 year, 2 years, 5 years and all available history on Kraken. Kraken history can be saved as a CSV file, for personal use.
- "What if I had bought?" and "Simulate monthly purchases": simulations with a coin's real past prices and an adjustable fee. They are not predictions.
- Training wallet: buy and sell coins with the real Kraken price and fictitious money, to practice without risk.
- Price alerts by value or by percentage. They work with the window closed, as long as NVDA is running and the computer is awake.
- Comparison between two coins.
- Currencies with a converter, and the official rate for the Brazilian real.
- "What is this?": short explanations in plain words.
- English, Portuguese (Brazil) and Spanish.

## Installing

You need NVDA 2024.1 or later. The last version tested is 2026.3.1.

1. Open the [Releases](https://github.com/Guilhermeirm/nvda-market-tools/releases) page and download the file ending in `.nvda-addon`.
2. Press Enter on the file and confirm the installation.
3. Restart NVDA when it asks.
4. Press NVDA+Alt+P. The first time, choose the default currency.

## Commands

- NVDA+Alt+P: opens Market Tools. It is also in the NVDA menu, Tools.
- NVDA+Alt+F: speaks the favorites without opening anything.
- Speak the active alerts: no default key. Choose one in the NVDA menu, Preferences, Input gestures, Market Tools category.

Inside the window:

- Up and down arrows: change coin.
- Right and left arrows: other information about the same coin.
- Space: speaks the value right now, with source and time.
- Enter: actions, such as favorites, alert, history, comparison and copying.
- Control+C: copies the current line with all its information.
- Control+Tab: changes tab.
- F5: updates now.
- Escape: closes.

The full manual comes with the add-on: in the NVDA add-on store, Installed add-ons, choose Help.

## Sources

- Powered by [CoinGecko](https://www.coingecko.com): the list of coins, search, and coins that Kraken does not have.
- Market Data: Kraken. Prices, alerts and history.
- [Frankfurter](https://frankfurter.dev): daily reference exchange rates.
- Central Bank of Brazil, PTAX, ODbL license: official rate for the Brazilian real.

None of these sources created, sponsors or endorses this add-on, and none is responsible for decisions made with the data.

## Privacy

- The add-on has no server, no account and no usage tracking. The author receives no data from you.
- Settings, favorites, alerts, the last 100 alerts that went off, the training wallet, and the latest Kraken and Frankfurter prices are stored on your computer, in the `marketTools` folder inside the NVDA configuration. The optional CoinGecko key is also there, without encryption.
- A CSV file of the history is created only when you ask to export, in the folder you choose.
- Requests go directly to the four sources above. Each one sees your IP address, the name and version of the add-on, and what was requested from it. CoinGecko also receives the text you search for in all coins and your key, if you use one.
- With the window closed, there are requests only when you use the favorites shortcut or have an active alert.
- Removing the add-on does not delete the `marketTools` folder. To erase everything, delete it with NVDA closed.

## Reporting problems

Open an [issue](https://github.com/Guilhermeirm/nvda-market-tools/issues) in English, Portuguese or Spanish, and say:

1. The versions of NVDA, Windows and Market Tools.
2. What you did, step by step.
3. What you heard and what you expected.

If it helps, include the lines of the NVDA log that mention Market Tools. Review them first: the log may contain your Windows user name and things from other programs. Never send your CoinGecko key or the file `dados.json`.

## For developers

Only the Python standard library is used. In the project folder:

- `py empacotar.py` creates the `.nvda-addon` package.
- `py idiomas.py` updates the translations.
- `py -m unittest discover -s tests` runs the tests. Window tests need wxPython and are skipped without it.

## License

Copyright (C) 2026 Guilherme Ítalo. [GNU General Public License, version 2](LICENSE).
