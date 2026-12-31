# JARVIS for MT5 | XAUUSD Public Edition

A local Python dashboard, a teaching EA for MetaTrader 5 and a small MQL5 bridge for connecting your own Expert Advisor.

> **Which EA am I getting?** The stock EA is a deliberately simplified replacement. It is **not the EA used for the author's private testing**. Private results, screenshots and performance claims do not apply to this release. The private strategy and its settings are omitted to protect proprietary work. There is no hidden upgrade switch.

## What the stock EA does

On each new bar it compares the last closed price with the mean of the last 20 closed prices. In Strategy Tester it buys the minimum volume when above the mean and closes at or below it. It is long-only and has no protective stops. This is a programming example, with no expected return.

| Where it runs | Behaviour |
| --- | --- |
| MT5 Strategy Tester | Simulates orders. Does not publish dashboard data. |
| Normal chart | Publishes bid and signal on ticks, at most once every two seconds. Never submits orders. |
| Python dashboard | Reads one local status file. No broker login, order controls or network server. |

This guide covers the optional standalone viewer. For the full voice assistant and chart interface use [main setup](README.md).

## 1. Install on Windows

1. Download the repository ZIP and extract it. Install desktop MetaTrader 5 and Python 3.10 or newer with Tkinter and the Python launcher. No pip packages or API keys are needed.
2. In MT5 choose **File > Open Data Folder**. Open **MQL5 > Experts** and copy the entire [JarvisPublic](Experts/JarvisPublic) folder there. Back up any existing folder of the same name first.
3. Press **F4** to open MetaEditor. Open **Experts > JarvisPublic > JarvisStock.mq5** and press **F7**. Confirm zero errors. Keep the .mqh beside the EA.
4. Return to MT5. In Navigator, right-click **Expert Advisors > Refresh**. Use a demo account and leave Algo Trading off for the chart demonstration.

## 2. See the dashboard

Open your broker's gold chart (for example XAUUSD or XAUUSDm), choose M15 and drag JarvisStock onto it. Open PowerShell in the extracted repository root and run

~~~powershell
py -3 dashboard.py
~~~

Leave the channel set to **stock**. After history loads and ticks arrive, check the symbol, bid and SMA state. A quote older than 30 seconds is hidden. Closed markets can cause this. Remove the EA from the chart and close the window to stop.

## 3. Run a simulation

Press **Ctrl+R** in MT5. Choose a single test, select JarvisStock, your gold symbol, M15 and a date range with available history. Choose real ticks if available, set the simulated deposit and press **Start**. Inspect the tester report and Journal. The dashboard does not display tester trades. Record the symbol, dates, spread and settings with any results you share.

## 4. Connect a custom EA

Follow [the custom EA walkthrough](CUSTOM_EA.md). Try the included no-order example first. Third-party EAs keep their own trading permissions and behaviour. The dashboard cannot prevent them from placing orders.

## Troubleshooting and checks

- **No status** - Check that the chart has ticks, the channel matches exactly and MT5 and Python run as the same Windows user. Check the Experts tab for errors.
- **Include error** - Copy the whole JarvisPublic folder, then recompile the .mq5 file.
- **Python launcher missing** - Try python dashboard.py with a Python installation that includes Tkinter.
- **Run the file-reader tests** - From the project root run py -3 test_dashboard.py.

## Security and license

See [SECURITY.md](SECURITY.md) and the [personal and educational license](LICENSE). Commercial use and real-money trading are outside this license. This is source-available software for study and simulation.

