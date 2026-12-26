"""Interactive ONVIF controls for one owner-selected private camera. No scanning."""
import argparse
from base64 import b64encode
from datetime import datetime, timezone
from getpass import getpass, GetPassWarning
import hashlib
from http.client import HTTPConnection, HTTPSConnection
from ipaddress import IPv4Address
import os
import re
import sys
from urllib.parse import urlsplit
import warnings
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from camera_viewer import LAN_NETWORKS

NS = {"tds":"http://www.onvif.org/ver10/device/wsdl",
      "trt":"http://www.onvif.org/ver10/media/wsdl",
      "tptz":"http://www.onvif.org/ver20/ptz/wsdl"}
OASIS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-"


def envelope(service, command, params, user, password):
    nonce = os.urandom(20)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = b64encode(hashlib.sha1(nonce+created.encode()+password.encode()).digest()).decode()
    return f"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:{service}="{NS[service]}" xmlns:tt="http://www.onvif.org/ver10/schema"
 xmlns:wsse="{OASIS}wssecurity-secext-1.0.xsd" xmlns:wsu="{OASIS}wssecurity-utility-1.0.xsd">
 <s:Header><wsse:Security s:mustUnderstand="1"><wsse:UsernameToken>
 <wsse:Username>{escape(user)}</wsse:Username>
 <wsse:Password Type="{OASIS}username-token-profile-1.0#PasswordDigest">{digest}</wsse:Password>
 <wsse:Nonce EncodingType="{OASIS}soap-message-security-1.0#Base64Binary">{b64encode(nonce).decode()}</wsse:Nonce>
 <wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security></s:Header>
 <s:Body><{service}:{command}>{params}</{service}:{command}></s:Body></s:Envelope>""".encode()


class Camera:
    def __init__(self,host,port,user,password,tls=True):
        if not any(IPv4Address(host) in net for net in LAN_NETWORKS) or not 1<=port<=65535:
            raise ValueError
        self.host,self.user,self.password = host,user,password
        self.tls = tls
        self.endpoints = {"tds":(port,"/onvif/device_service")}

    def call(self,service,command,body=""):
        port,path = self.endpoints[service]
        connection = (HTTPSConnection if self.tls else HTTPConnection)(self.host,port,timeout=5)
        try:
            data = envelope(service,command,body,self.user,self.password)
            connection.request("POST",path,data,{"Content-Type":
                f'application/soap+xml; charset=utf-8; action="{NS[service]}/{command}"'})
            response = connection.getresponse()
            raw = response.read(1048577)
            if response.status!=200 or len(raw)>1048576 or b"<!" in raw or b"\x00" in raw:
                raise ValueError
            result = ET.fromstring(raw).find(".//{*}"+command+"Response")
            if result is None:
                raise ValueError
            return result
        finally:
            connection.close()

    def profiles(self):
        caps = self.call("tds","GetCapabilities","<tds:Category>All</tds:Category>")
        for name,service in (("Media","trt"),("PTZ","tptz")):
            url = caps.findtext(".//{*}"+name+"/{*}XAddr")
            if not url:
                continue
            addr = urlsplit(url)
            if (addr.hostname!=self.host or addr.scheme!=("https" if self.tls else "http")
                    or addr.username is not None or addr.query or addr.fragment
                    or not re.fullmatch(r"/[a-zA-Z0-9_./-]+",addr.path) or ".." in addr.path):
                raise ValueError
            self.endpoints[service] = addr.port or (443 if self.tls else 80),addr.path
        return self.call("trt","GetProfiles").findall("{*}Profiles")

    def action(self,profile,operation):
        config = profile.find("{*}PTZConfiguration")
        if config is None or "tptz" not in self.endpoints:
            raise ValueError
        head = "<tptz:ProfileToken>"+escape(profile.attrib["token"])+"</tptz:ProfileToken>"
        presets = self.call("tptz","GetPresets",head).findall("{*}Preset") if operation in ("presets","goto") else []
        if operation in ("presets","goto"):
            for i,preset in enumerate(presets,1):
                print(i,clean(preset.findtext("{*}Name") or "Preset"))
            if operation=="presets":
                return
            token = choose(presets).attrib["token"]
            cmd,params="GotoPreset","<tptz:PresetToken>"+escape(token)+"</tptz:PresetToken>"
        elif operation=="save":
            name = input("New preset name: ")
            if not re.fullmatch(r"[A-Za-z0-9 _-]{1,24}",name):
                raise ValueError
            cmd,params = "SetPreset","<tptz:PresetName>"+name+"</tptz:PresetName>"
        elif operation=="stop":
            self.call("tptz","Stop",head)
            return
        else:
            zoom = operation in ("in","out")
            group = "Zoom" if zoom else "PanTilt"
            options = self.call("tptz","GetConfigurationOptions",
                "<tptz:ConfigurationToken>"+escape(config.attrib["token"])+"</tptz:ConfigurationToken>")
            uri = "http://www.onvif.org/ver10/tptz/"+group+"Spaces/TranslationGenericSpace"
            spaces = options.findall(".//{*}Relative"+group+"TranslationSpace/{*}URI")
            if not any(s.text==uri for s in spaces):
                raise ValueError
            x = {"left":-.05,"right":.05,"in":.05,"out":-.05}.get(operation,0)
            y = {"up":.05,"down":-.05}.get(operation,0)
            coords = f'x="{x}"' if zoom else f'x="{x}" y="{y}"'
            cmd="RelativeMove"
            params=f'<tptz:Translation><tt:{group} {coords} space="{uri}"/></tptz:Translation>'
        print("Movement changes the view. Recheck all fixed zones before resuming monitoring.")
        if input(f"Type YES to apply {operation} on the selected profile: ")=="YES":
            self.call("tptz",cmd,head+params)
            print("Device accepted the command.")


def clean(value):
    return re.sub(r"[^A-Za-z0-9 _-]","",value)[:32]


def choose(items):
    number = int(input("Choose a listed number: "))
    if not 1<=number<=len(items):
        raise ValueError
    return items[number-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=("profiles","left","right","up","down","in","out",
                                             "presets","save","goto","stop"))
    parser.add_argument("--port",type=int)
    parser.add_argument("--lan-http",action="store_true",help="opt into unencrypted ONVIF on trusted private LAN")
    args=parser.parse_args()
    if not sys.stdin.isatty():
        return 1
    warnings.simplefilter("error",GetPassWarning)
    if args.lan_http:
        print("Unencrypted LAN transport. Use only on a trusted network.")
    camera=Camera(getpass("Private camera IPv4 (hidden): ").strip(),
                  args.port or (80 if args.lan_http else 443),
                  getpass("ONVIF user (hidden): "),getpass("ONVIF password (hidden): "),not args.lan_http)
    profiles=camera.profiles()
    for i,p in enumerate(profiles,1):
        print(i,clean(p.findtext("{*}Name") or "Profile"),
              "PTZ" if p.find("{*}PTZConfiguration") is not None else "Fixed")
    if args.operation!="profiles":
        camera.action(choose(profiles),args.operation)
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt,EOFError):
        sys.exit(130)
    except Exception:
        print("Cannot complete ONVIF request. Check support, clock, TLS, login and selected profile.")
        sys.exit(1)
