#ifndef JARVIS_PUBLIC_MQH
#define JARVIS_PUBLIC_MQH
// One writer per channel. No account data or order commands.
bool PublishJarvis(const string channel,const string state,const double bid)
{
   if(MQLInfoInteger(MQL_TESTER)) return false;
   if(StringLen(channel)<1 || StringLen(channel)>32 || StringLen(state)>64) return false;
   for(int i=0;i<StringLen(channel);i++){
      ushort c=StringGetCharacter(channel,i);
      if(!((c>='a' && c<='z') || (c>='A' && c<='Z') ||
           (c>='0' && c<='9') || c=='_')) return false;
   }
   int h=FileOpen("JarvisPublic_"+channel+".csv",FILE_WRITE|FILE_CSV|FILE_COMMON|FILE_ANSI|FILE_SHARE_READ,',');
   if(h==INVALID_HANDLE) return false;
   uint n=FileWrite(h,(long)TimeGMT(),_Symbol,DoubleToString(bid,_Digits),state);
   FileClose(h);
   return n>0;
}
#endif
