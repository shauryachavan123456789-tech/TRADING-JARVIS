#property version "1.00"
#property description "Public teaching example. Orders only inside Strategy Tester."
#include <Trade/Trade.mqh>
#include "JarvisPublic.mqh"
CTrade trade;
const int PERIOD_BARS=20;
datetime lastBar=0;
string signal="Waiting for history";

void OnTick()
{
   datetime bar=iTime(_Symbol,_Period,0);
   if(bar==0) return;
   if(bar!=lastBar){
      double prices[];
      if(CopyClose(_Symbol,_Period,1,PERIOD_BARS,prices)!=PERIOD_BARS) return;
      lastBar=bar;
      double sum=0;
      for(int i=0;i<PERIOD_BARS;i++) sum+=prices[i];
      bool above=prices[PERIOD_BARS-1]>sum/PERIOD_BARS;
      signal=above ? "Above SMA20" : "At or below SMA20";
      if(MQLInfoInteger(MQL_TESTER)){
         bool held=PositionSelect(_Symbol);
         if(above && !held){
            if(!trade.Buy(SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN),_Symbol))
               Print("Test buy failed: ",trade.ResultRetcodeDescription());
         }else if(!above && held){
            if(!trade.PositionClose(_Symbol))
               Print("Test close failed: ",trade.ResultRetcodeDescription());
         }
         return;
      }
   }
   if(MQLInfoInteger(MQL_TESTER)) return;
   static datetime sent=0;
   if(TimeGMT()-sent>=2 && PublishJarvis("stock",signal,SymbolInfoDouble(_Symbol,SYMBOL_BID)))
      sent=TimeGMT();
}
