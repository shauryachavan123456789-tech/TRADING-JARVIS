# JARVIS Trading | Full public edition

Windows assistant for XAUUSD with the original browser interface, Gemini chat and voice, MT5 market data, interactive charts, alerts and research tools. The stock EA is a simplified SMA demonstration, separate from the EA used in private testing. Historical research statistics describe indicator studies only. They do not measure JarvisStock.

## Install and launch

1. Extract the entire ZIP into a writable permanent folder. Install Windows x64 Python 3.12 with pip and the Python launcher. Open desktop MT5 on a demo account.
2. Double-click **Setup.cmd**. It creates jarvis/.venv, downloads the original requirements from PyPI, checks dependencies and offers to start the app. If exact versions fail it retries the original unpinned list. Internet access is required. It never replaces your existing JARVIS installation.
3. Later use **Start JARVIS.cmd**. Keep its console open. The browser opens automatically on 127.0.0.1 port 8776 with a private pairing token. Close the console to stop the server.
4. For chat and voice, enter your own Gemini API key in Settings or set GEMINI_API_KEY in jarvis/.env and restart. Grant microphone access for voice. Set JARVIS_SYMBOL in the same file if the broker uses a suffix. Never share this file or the browser launch URL.
5. Open the chart and toggle Signals, SMC, EMA 50, Levels and Trades. These are built into the browser. Load chart history in MT5 if data is missing. No EA is required for market charts.

## Optional MT5 bridge

Run **Install EA.cmd**, select the data folder of your demo terminal and compile JarvisStock.mq5 with F7. Follow the [EA guide](EA_GUIDE.md) for manual installation and simulation. Open Bot in the main app. The standalone dashboard.py is optional. Leave Algo Trading disabled for chart monitoring.

For [custom EAs](CUSTOM_EA.md), set JARVIS_CHANNEL=my_ea in jarvis/.env and restart after installing the example. The public bridge cannot control orders. A third-party EA can still trade independently.

## Optional model indicators

Private models and forward logs are excluded. To build fresh H1 and M15 models from locally available history, open Command Prompt in this folder after setup. Run each line only after the previous one succeeds. Training needs sufficient broker history and can take considerable time.

~~~bat
jarvis\.venv\Scripts\python.exe lab\scripts\fetch_context.py --out lab/data_ctx
jarvis\.venv\Scripts\python.exe lab\scripts\market_model.py --tf M15
jarvis\.venv\Scripts\python.exe lab\scripts\market_model.py --tf H1
lab\start_forward_test.bat
~~~

Keep the forward monitor open for model readings. Never load pickle files from other people. The private bot report and personal history are deliberately absent. Research tools and alerts are independent of the public EA.

## Privacy and permissions

Keep the server local. The assistant includes desktop automation, email and optional external services. Review permissions and data before enabling them. Gemini requests can send prompts and context to Google. Do not expose the server to the internet. After first launch, never upload your working installation. Publish only the clean source ZIP contents.

[Security](SECURITY.md) | [Personal use license](LICENSE) | [Chart attribution](jarvis/web/vendor/README.md)
