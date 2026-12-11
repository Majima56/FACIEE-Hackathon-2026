#include <cassert>
#include <iostream>
#include <deque>
#include <vector>
#include <string>
#include "IoTLink.h"
uint32_t fakeMillis=0;
using Bytes=std::vector<uint8_t>;
struct Fake : Stream {
    std::deque<uint8_t> in; std::string command; Bytes packet;
    int raw=0; int connects=0, publishes=0, acks=0, pings=0; bool rejectFirst=true, joined=false;
    bool stallNextRawWrite=false;
    int available() override {return in.size();}
    int read() override {if(in.empty())return -1;int c=in.front();in.pop_front();return c;}
    void text(const std::string& s){for(auto c:s)in.push_back(c);}
    void data(const Bytes& b){text("\r\n+IPD,"+std::to_string(b.size())+":");for(auto c:b)in.push_back(c);}
    void handlePacket(){
        uint32_t n=0,m=1;size_t p=1;while(true){auto c=packet.at(p++);n+=(c&127)*m;if(!(c&128))break;m*=128;}assert(n==packet.size()-p);
        switch(packet[0]){
        case 0x10: assert(packet==Bytes({0x10,0x16,0,4,'M','Q','T','T',4,2,0,60,0,10,'e','s','p','8','2','6','6','-','0','1'}));data({0x20,2,0,0});break;
        case 0x82: assert(packet.back()==1);data({0x90,3,packet[p],packet[p+1],1});break;
        case 0x32:{auto l=packet[p]*256+packet[p+1];auto j=p+2+l;assert(j+2<=packet.size());++publishes;data({0x40,2,packet[j],packet[j+1]});break;}
        case 0x40: assert(packet==Bytes({0x40,2,0,9}));++acks;break;
        case 0xc0: assert(packet.size()==2);++pings;data({0xd0,0});break;
        default:assert(false);
        }
        text("\r\nSEND OK\r\n");packet.clear();
    }
    void at(){
        if(command=="AT+CIPCLOSE")text("\r\nERROR\r\n");
        else if(command=="AT+CWJAP?")text(joined?"\r\n+CWJAP:\"Hackathon-IoT\",\"aa\",11,-50\r\nOK\r\n":"\r\nOK\r\n");
        else if(command.find("AT+CWJAP=")==0){assert(command=="AT+CWJAP=\"Hackathon-IoT\",\"test-password\"");joined=true;text("\r\nWIFI CONNECTED\r\nWIFI GOT IP\r\nOK\r\n");}
        else if(command.find("AT+CIPSSLCPSK=")==0){assert(command=="AT+CIPSSLCPSK=\"0123456789abcdef0123456789abcdef\",\"esp8266-01\"");text("\r\nOK\r\n");}
        else if(command.find("AT+CIPSTART=")==0){++connects;if(rejectFirst){rejectFirst=false;text("\r\nERROR\r\n");}else text("\r\nCONNECT\r\nOK\r\n");}
        else if(command.find("AT+CIPSEND=")==0){raw=std::stoi(command.substr(11));text("\r\nOK\r\n> ");}
        else text("\r\nOK\r\n");
        command.clear();
    }
    size_t write(uint8_t c) override {
        if(raw){
            if(stallNextRawWrite){stallNextRawWrite=false;fakeMillis+=16000;}
            packet.push_back(c);if(--raw==0)handlePacket();
        }
        else if(c=='\n')at();else if(c!='\r')command.push_back(c);
        return 1;
    }
    void incoming(bool retained=false){
        std::string topic="iot/esp8266-01/command", payload="{\"test\":\"abc\"}";
        Bytes b={(uint8_t)(retained?0x33:0x32),(uint8_t)(4+topic.size()+payload.size()),0,(uint8_t)topic.size()};
        b.insert(b.end(),topic.begin(),topic.end());b.push_back(0);b.push_back(9);b.insert(b.end(),payload.begin(),payload.end());
        // Split a MQTT packet over separate +IPD frames, including fixed header.
        data(Bytes(b.begin(),b.begin()+1));data(Bytes(b.begin()+1,b.begin()+8));data(Bytes(b.begin()+8,b.end()));
    }
};
int calls=0;
void callback(const uint8_t* b,uint16_t n,bool){assert(std::string((const char*)b,n)=="{\"test\":\"abc\"}");++calls;}
int main(){Fake f;IoTLink l(f,"Hackathon-IoT","test-password","esp8266-01","0123456789abcdef0123456789abcdef");l.begin(callback);
    auto spin=[&](uint32_t ms){for(uint32_t i=0;i<ms;++i){++fakeMillis;l.poll();}};
    spin(10000);assert(l.connected()&&l.idle()&&l.sessions()==1&&f.connects==2);
    assert(!l.publish("command","invalid")); assert(l.publish("telemetry","{\"demo\":true}"));spin(2000);assert(l.acknowledged()==1&&f.publishes==1);
    std::string large(384,'x');assert(l.publish("event",large.c_str()));spin(3000);assert(l.acknowledged()==2);
    f.incoming();spin(1000);assert(calls==1&&f.acks==1);f.incoming(true);spin(1000);assert(calls==1&&f.acks==2);
    spin(30000);assert(f.pings>=1&&l.connected());f.text("\r\nCLOSED\r\n");spin(10000);assert(l.connected()&&l.sessions()==2);
    // A long scheduling pause leaves the ESP waiting for the rest of CIPSEND.
    // Recovery must finish that byte count before issuing a fresh AT probe.
    f.stallNextRawWrite=true;assert(l.publish("telemetry",large.c_str()));spin(12000);
    assert(l.connected()&&l.idle()&&l.sessions()==3&&f.raw==0);
    const auto acknowledged=l.acknowledged();
    assert(l.publish("telemetry","{\"demo\":true}"));spin(2000);assert(l.acknowledged()==acknowledged+1);
    std::cout<<"PASS: connect retry, MQTT framing, QoS1, fragmented commands, retained rejection, keepalive and CIPSEND timeout recovery\n";
}
