#pragma once
#include <Arduino.h>
#include <string.h>
#include <stdio.h>
#include <stdint.h>

// MQTT 3.1.1 over the existing ESP-AT TLS-PSK single socket.
// Call poll frequently; callbacks must be short and must not call publish().
class IoTLink {
public:
    typedef void (*CommandHandler)(const uint8_t*, uint16_t, bool duplicate);
    IoTLink(Stream& uart, const char* ssid, const char* wifi, const char* identity,
            const char* psk, const char* broker = "192.168.50.1")
        : uart_(uart), ssid_(ssid), wifi_(wifi), id_(identity), psk_(psk), broker_(broker) {}
    void begin(CommandHandler handler) {
        handler_ = handler;
        snprintf(commandTopic_, sizeof commandTopic_, "iot/%s/command", id_);
        phase_ = Backoff; due_ = millis();
    }
    bool connected() const { return connected_; }
    bool idle() const { return phase_ == Online && !failed_ && !closed_; }
    bool canReadTimingSensitiveSensor() const {
        return (idle() || phase_ == Backoff) && !wire_ && !ipdLeft_ && !rxLen_ && !lineLen_;
    }
    uint32_t acknowledged() const { return acknowledged_; }
    uint32_t sessions() const { return sessions_; }
    const char* lastError() const { return error_; }
    // Non-retained QoS 1. True = queued, not yet acknowledged. Lost on link failure.
    bool publish(const char* suffix, const uint8_t* payload, uint16_t length) {
        if (!idle() || length > 384 || (length && !payload)) return false;
        if (strcmp(suffix,"telemetry") && strcmp(suffix,"event") && strcmp(suffix,"state") &&
            strcmp(suffix,"status") && strcmp(suffix,"capabilities")) return false;
        char topic[80]; int n = snprintf(topic, sizeof topic, "iot/%s/%s", id_, suffix);
        if (n < 0 || n >= (int)sizeof topic) return false;
        uint16_t body = 2+n+2+length;
        uint16_t pos = header(0x32, body);
        put16(tx_+pos, n); pos+=2; memcpy(tx_+pos,topic,n); pos+=n;
        expectedId_=nextId(); put16(tx_+pos,expectedId_); pos+=2;
        if(length) memcpy(tx_+pos,payload,length);
        send(pos+length, WaitPuback); return true;
    }
    bool publish(const char* suffix, const char* payload) {
        size_t n=strlen(payload); return n<=384 && publish(suffix,(const uint8_t*)payload,(uint16_t)n);
    }
    void poll() {
        drain();
        // After the CIPSEND prompt the ESP consumes exactly the declared byte
        // count. Even on a timeout, finish that bounded send before issuing
        // AT again. Otherwise it interprets the recovery probes as payload.
        if (phase_ == SendResult && wire_) { advanceWire(); return; }
        if (phase_ == Backoff) {
            if (expired(due_)) { resetParser(); issue("AT", Probe); }
            return;
        }
        if (failed_ || (closed_ && phase_>=Open && phase_!=Backoff)) { retry("ESP/socket error"); return; }
        if (phase_ != Online && expired(due_)) { retry("operation timeout"); return; }
        if (wire_) { advanceWire(); return; }
        if (err_) {
            if (phase_==CloseOld) { issue("AT+SYSSTORE=0", Store); return; }
            retry("AT command rejected"); return;
        }
        switch(phase_) {
        case Probe: if(ok_) issue("ATE0", Echo); break;
        case Echo: if(ok_) issue("AT+CIPCLOSE", CloseOld); break;
        case CloseOld: if(ok_) issue("AT+SYSSTORE=0", Store); break;
        case Store: if(ok_) issue("AT+UART_CUR=115200,8,1,0,0", Uart); break;
        case Uart: if(ok_) issue("AT+CWMODE=1", Mode); break;
        case Mode: if(ok_) issue("AT+CIPMUX=0", Mux); break;
        case Mux: if(ok_) issue("AT+CIPMODE=0", Trans); break;
        case Trans: if(ok_) issue("AT+CIPRECVMODE=0", Recv); break;
        case Recv: if(ok_) issue("AT+CIPDINFO=0", Info); break;
        case Info: if(ok_) { associated_=false; issue("AT+CWJAP?", CheckWifi); } break;
        case CheckWifi: if(ok_) {
            if(associated_) issue("AT+CIPSSLCCIPHER=1,0x00A8", Cipher);
            else if(makePair("AT+CWJAP=",ssid_,wifi_)) issue(at_, Join, 60000);
            else retry("Wi-Fi config too long");
        } break;
        case Join: if(ok_) issue("AT+CIPSSLCCIPHER=1,0x00A8", Cipher); break;
        case Cipher: if(ok_) {
            if(makePair("AT+CIPSSLCPSK=",psk_,id_)) issue(at_, Key);
            else retry("PSK config too long");
        } break;
        case Key: if(ok_) {
            int n=snprintf(at_,sizeof at_,"AT+CIPSTART=\"SSL\",\"%s\",8883",broker_);
            if(n<0 || n>=(int)sizeof at_) retry("broker too long"); else issue(at_,Open,60000);
        } break;
        case Open: if(ok_ && opened_) connectPacket(); break;
        case SendPrompt: if(prompt_) { clearFlags(); phase_=SendResult; due_=millis()+15000; startWire(tx_,txLen_,false); } break;
        case SendResult: if(sent_) { phase_=afterSend_; lastTx_=millis(); due_=millis()+15000; } break;
        case WaitConnack: case WaitSuback: case WaitPuback: case WaitPing: case Online:
            processPacket();
            if(phase_==Online && millis()-lastTx_>=25000UL) { tx_[0]=0xc0; tx_[1]=0; send(2,WaitPing); }
            break;
        default: break;
        }
    }
private:
    enum Phase : uint8_t { Backoff,Probe,Echo,CloseOld,Store,Uart,Mode,Mux,Trans,Recv,Info,CheckWifi,Join,Cipher,Key,Open,SendPrompt,SendResult,WaitConnack,WaitSuback,WaitPuback,WaitPing,Online };
    Stream& uart_; const char *ssid_, *wifi_, *id_, *psk_, *broker_;
    CommandHandler handler_=nullptr;
    Phase phase_=Backoff, afterSend_=Online, resume_=Online;
    bool ok_=false, err_=false, prompt_=false, sent_=false, opened_=false, closed_=false, failed_=false, associated_=false, connected_=false;
    uint32_t due_=0,lastTx_=0,sessions_=0,acknowledged_=0,backoff_=2000;
    uint16_t packetId_=0,expectedId_=0,txLen_=0,rxLen_=0,ipdLeft_=0,lineLen_=0;
    uint8_t tx_[512],rx_[1024]; char line_[256],at_[256],commandTopic_[80];
    const char* error_="starting";
    const uint8_t* wire_=nullptr; uint16_t wireLen_=0,wirePos_=0; bool wireCRLF_=false; uint32_t wireNext_=0;
    static bool expired(uint32_t t) { return (int32_t)(millis()-t)>=0; }
    static uint16_t get16(const uint8_t* p) { return ((uint16_t)p[0]<<8)|p[1]; }
    static void put16(uint8_t* p,uint16_t v) { p[0]=v>>8;p[1]=v; }
    uint16_t nextId() { if(++packetId_==0) ++packetId_; return packetId_; }
    void clearFlags() { ok_=err_=prompt_=sent_=opened_=closed_=false; }
    void resetParser() { wire_=nullptr; clearFlags(); failed_=false; rxLen_=ipdLeft_=lineLen_=0; }
    void retry(const char* why) { error_=why; connected_=false; phase_=Backoff; due_=millis()+backoff_; if(backoff_<16000) backoff_*=2; resetParser(); }
    void startWire(const uint8_t* data,uint16_t n,bool crlf) {
        wire_=data;wireLen_=n;wirePos_=0;wireCRLF_=crlf;wireNext_=millis();
    }
    void advanceWire() {
        if(!expired(wireNext_)) return;
        if(wirePos_<wireLen_) uart_.write(wire_[wirePos_]);
        else uart_.write((uint8_t)(wirePos_==wireLen_?'\r':'\n'));
        ++wirePos_;wireNext_=millis()+3;
        if(wirePos_==wireLen_+(wireCRLF_?2:0)) wire_=nullptr;
    }
    void issue(const char* cmd,Phase phase,uint32_t timeout=10000) {
        clearFlags(); phase_=phase; due_=millis()+timeout;
        startWire((const uint8_t*)cmd,strlen(cmd),true);
    }
    bool appendQuoted(char*& p,const char* s) {
        char* end=at_+sizeof at_-1;
        if(p>=end) return false;
        *p++='"';
        while(*s) { char c=*s++; if(c=='\r'||c=='\n') return false;
            if(c=='\\'||c=='"'||c==',') { if(p>=end) return false; *p++='\\'; }
            if(p>=end) return false;
            *p++=c;
        }
        if(p>=end) return false;
        *p++='"'; *p=0; return true;
    }
    bool makePair(const char* prefix,const char* a,const char* b) {
        strcpy(at_,prefix); char* p=at_+strlen(at_); if(!appendQuoted(p,a)||p>=at_+sizeof at_-1) return false; *p++=','; return appendQuoted(p,b);
    }
    void onLine() {
        line_[lineLen_]=0;
        if(!strcmp(line_,"OK")) ok_=true;
        else if(!strcmp(line_,"ERROR")||!strcmp(line_,"FAIL")||!strcmp(line_,"SEND FAIL")||!strncmp(line_,"busy",4)) err_=true;
        else if(!strcmp(line_,"SEND OK")) sent_=true;
        else if(!strcmp(line_,"CONNECT")) opened_=true;
        else if(!strcmp(line_,"CLOSED")||!strcmp(line_,"WIFI DISCONNECT")) {
            if(phase_>=Open) closed_=true;
        } else if(!strcmp(line_,"ready") && phase_!=Backoff && phase_!=Probe) failed_=true;
        else if(!strncmp(line_,"+CWJAP:\"",8)) {
            size_t n=strlen(ssid_); associated_=n+8<lineLen_&&!strncmp(line_+8,ssid_,n)&&line_[8+n]=='"';
        }
        lineLen_=0;
    }
    void drain() {
        while(uart_.available()>0) {
            int r=uart_.read(); if(r<0) break; uint8_t c=(uint8_t)r;
            if(ipdLeft_) { if(rxLen_<sizeof rx_) rx_[rxLen_++]=c; else failed_=true; --ipdLeft_; continue; }
            if(c=='>' && !lineLen_) { prompt_=true; continue; }
            if(c=='\r') continue;
            if(c=='\n') { if(lineLen_) onLine(); continue; }
            if(!lineLen_ && c==' ') continue;
            if(c==':' && lineLen_>=6 && !memcmp(line_,"+IPD,",5)) {
                uint32_t len=0; for(uint16_t i=5;i<lineLen_;++i) { if(line_[i]<'0'||line_[i]>'9') { failed_=true;len=0;break; } len=len*10+line_[i]-'0'; if(len>65535) { failed_=true;len=0;break; } }
                ipdLeft_=(uint16_t)len; lineLen_=0; continue;
            }
            if(lineLen_<sizeof line_-1) line_[lineLen_++]=(char)c; else { failed_=true;lineLen_=0; }
        }
    }
    uint16_t header(uint8_t type,uint16_t body) {
        tx_[0]=type; uint16_t pos=1; do { uint8_t b=body%128; body/=128; tx_[pos++]=b|(body?128:0); } while(body); return pos;
    }
    void send(uint16_t size,Phase after) {
        txLen_=size; afterSend_=after; snprintf(at_,sizeof at_,"AT+CIPSEND=%u",(unsigned)size); issue(at_,SendPrompt);
    }
    void connectPacket() {
        size_t n=strlen(id_); if(n>48) {retry("identity too long");return;}
        uint16_t p=header(0x10,12+n); const uint8_t v[]={0,4,'M','Q','T','T',4,2,0,60};
        memcpy(tx_+p,v,sizeof v);p+=sizeof v;put16(tx_+p,n);p+=2;memcpy(tx_+p,id_,n);send(p+n,WaitConnack);
    }
    void subscribePacket() {
        uint16_t n=strlen(commandTopic_),p=header(0x82,5+n); expectedId_=nextId();put16(tx_+p,expectedId_);p+=2;put16(tx_+p,n);p+=2;memcpy(tx_+p,commandTopic_,n);p+=n;tx_[p++]=1;send(p,WaitSuback);
    }
    void processPacket() {
        if(rxLen_<2) return;
        uint32_t len=0,mult=1; uint16_t p=1;
        while(true) { if(p>=rxLen_) return; uint8_t c=rx_[p++]; len+=(c&127)*mult;
            if(!(c&128)) break;
            if(p==5) {retry("invalid MQTT length");return;} mult*=128;
        }
        if(len>sizeof rx_-p) {retry("MQTT packet exceeds buffer");return;}
        uint16_t total=p+(uint16_t)len; if(rxLen_<total) return;
        uint8_t h=rx_[0]; const uint8_t* b=rx_+p;
        enum Action { None, Sub, Ack } action=None; uint16_t incomingId=0;
        if(h==0x20 && phase_==WaitConnack && len==2 && b[0]==0 && b[1]==0) action=Sub;
        else if(h==0x90 && phase_==WaitSuback && len==3 && get16(b)==expectedId_ && b[2]==1) {
            phase_=Online;connected_=true; ++sessions_;backoff_=2000;error_="none";
        } else if(h==0x40 && phase_==WaitPuback && len==2 && get16(b)==expectedId_) { ++acknowledged_;phase_=Online; }
        else if(h==0xd0 && phase_==WaitPing && len==0) phase_=Online;
        else if((h&0xf0)==0x30 && connected_ && (phase_==Online || phase_==WaitPuback || phase_==WaitPing)) {
            uint8_t qos=(h>>1)&3; if(len<2 || qos>1) {retry("invalid command QoS");return;}
            uint16_t n=get16(b); if(len<2UL+n+(qos?2:0)) {retry("invalid command packet");return;}
            uint16_t off=2+n; if(qos) { incomingId=get16(b+off);off+=2;if(!incomingId){retry("invalid packet id");return;} }
            if(!(h&1) && n==strlen(commandTopic_) && !memcmp(b+2,commandTopic_,n) && len-off<=384 && handler_) handler_(b+off,(uint16_t)(len-off),(h&8)!=0);
            if(qos) action=Ack;
        } else { retry("unexpected MQTT packet");return; }
        memmove(rx_,rx_+total,rxLen_-total);rxLen_-=total;
        if(action==Sub) subscribePacket();
        if(action==Ack) { resume_=phase_;tx_[0]=0x40;tx_[1]=2;put16(tx_+2,incomingId);send(4,resume_); }
    }
};
