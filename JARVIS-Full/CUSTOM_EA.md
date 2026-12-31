# Connect your own Expert Advisor

## Try the example first

1. Complete the installation in the [EA guide](EA_GUIDE.md). In MetaEditor open **CustomExample.mq5** from Experts/JarvisPublic and press F7.
2. Refresh Expert Advisors in MT5. Open a second demo chart and attach CustomExample. Keep Algo Trading off. Use one EA per chart.
3. Run the dashboard and replace stock with **my_ea** in the channel field. It updates automatically. Expect **Watching** and the latest bid after a tick. Switch back to stock to see the original feed.

## Add status to an existing EA

Work on a backup of your own .mq5 source in a demo terminal. A compiled .ex5 alone cannot be edited this way. Ask its developer for bridge support if you lack source.

1. Copy JarvisPublic.mqh beside your .mq5 source. Add this line near the top, outside all functions.

~~~cpp
#include "JarvisPublic.mqh"
~~~

2. Paste this block inside the existing OnTick function before early returns. Do not create a second OnTick or return early from your trading logic.

~~~cpp
{
   static datetime lastReport=0;
   if(TimeGMT()-lastReport>=2 &&
      PublishJarvis("gold_demo","Monitoring",SymbolInfoDouble(_Symbol,SYMBOL_BID)))
      lastReport=TimeGMT();
}
~~~

3. Replace gold_demo with a unique channel (1-32 ASCII letters, digits or underscores). Replace Monitoring with a short printable ASCII status, 1-64 characters without commas or line breaks. Never send secrets, account identifiers or proprietary rules.
4. Compile with F7. Attach the modified EA to a separate demo chart with trading disabled. Type the same channel in the dashboard and check the bid against Market Watch.
5. To disconnect, remove the EA from the chart. Restore your backup and recompile to undo the integration.

## Interface

The bridge overwrites one CSV record in MT5 Common Files per channel. Fields are UTC epoch seconds, chart symbol, bid and status. Strategy Tester writes are disabled. Two writers using one channel will overwrite each other. The viewer does not load EA binaries or send commands. Adding the bridge does not change a custom EA into a tester-only EA.

