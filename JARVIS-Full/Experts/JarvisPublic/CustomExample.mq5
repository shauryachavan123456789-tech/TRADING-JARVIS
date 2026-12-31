#property version "1.00"
#include "JarvisPublic.mqh"

void OnTick()
{
   static datetime sent=0;
   if(TimeGMT()-sent>=2 && PublishJarvis("my_ea","Watching",SymbolInfoDouble(_Symbol,SYMBOL_BID)))
      sent=TimeGMT();
}
