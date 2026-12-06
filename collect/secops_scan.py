#!/usr/bin/env python3
"""为「09 网络安全与运维」栏目采集候选。

只用 GitHub 公开搜索接口，不写 token、不改任何仓库；结果落在 collect/cache/secops/ 里便于复跑。
检索分十组，对应栏目的六个子分类（零信任、流量 Bot、可观测各拆成两组细检索）：

  --set iam     零信任与身份安全
  --set iam2    零信任与身份安全（细检索：OIDC/WebAuthn、访问控制、特权与密钥管理）
  --set traffic 流量分析与Bot识别
  --set traffic2 流量分析与Bot识别（细检索：抓包、日志、爬虫框架、OSINT、限流）
  --set waf     WAF与边缘防护
  --set waf2    WAF与边缘防护第二轮扩池：云厂商 WAF 工具链、服务网格与入口安全、
                K8s 准入与运行时安全、AI/LLM 防护、GraphQL 与 API 安全、
                PoW 验证与反爬、TLS 指纹与流量清洗（第 108 轮新增）
  --set obs     监控告警与可观测
  --set obs2    监控告警与可观测（细检索：eBPF、SLO、日志管道、告警降噪、指标存储）
  --set audit   漏洞扫描与安全审计
  --set vuln2   漏洞扫描与安全审计（细检索：SAST 引擎族、依赖与 SBOM、镜像与 IaC 合规、
                Secrets 检测、DAST 与 API 安全、模糊测试、二进制逆向、供应链签名、DFIR）
  --set ops     服务器与容器运维
十组都跑用 --set all。
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "collect" / "cache" / "secops"
API = "https://api.github.com/search/repositories"
UA = "thzh-idea-catalogue/1.0"

# 零信任与身份安全
IAM_QUERIES = [
    ("iam-zerotrust", "topic:zero-trust stars:>80"),
    ("iam-iam", "topic:identity-management stars:>60"),
    ("iam-sso", "topic:sso stars:>150"),
    ("iam-oauth", "topic:oauth stars:>120"),
    ("iam-passwordless", "topic:passwordless stars:>40"),
    ("iam-pam", "topic:privileged-access stars:>30"),
    ("iam-posture", "topic:posture-management stars:>30"),
    ("iam-cert", "topic:certificate-management stars:>40"),
    ("iam-webauthn", "topic:webauthn stars:>60"),
    ("iam-passkey", "topic:passkey stars:>40"),
    ("iam-secrets", "topic:secrets-management stars:>200"),
    ("iam-zerotrustdesc", '"zero trust" in:description stars:>60'),
    ("iam-mtls", "topic:mtls stars:>80"),
    ("iam-vpn", "topic:vpn stars:>800"),
]

# 零信任与身份安全（第 67 轮新增）
# 原来十四条检索式只盯着 topic:zero-trust / topic:sso / topic:oauth 这类通用标签，
# 把真正占大头的几类整片漏掉了：
# 无密码与 Passkey 客户端、细粒度授权与策略引擎（OPA/Casbin 之外）、
# 身份相关中间件与 SDK、证书与密钥的自动化签发、
# 以及「零信任」里最吃重的那半边——微分段与持续验证的访问代理。
IAM2_QUERIES = [
    ("iam2-passkeyclient", '"passkey" in:description stars:>25'),
    ("iam2-webauthnclient", '"webauthn" in:description stars:>30'),
    ("iam2-fido", '"fido2" in:description stars:>40'),
    ("iam2-passwordlessdesc", '"passwordless" in:description stars:>60'),
    ("iam2-magiclink", '"magic link" in:description stars:>25'),
    ("iam2-otp", '"one-time password" in:description stars:>30'),
    ("iam2-totp", '"totp" in:description stars:>40'),
    ("iam2-authz", '"authorization" in:description "policy" stars:>80'),
    ("iam2-abac", '"attribute based access control" in:description stars:>20'),
    ("iam2-rbac", '"role based access control" in:description stars:>40'),
    ("iam2-oidcprovider", '"openid connect" in:description stars:>60'),
    ("iam2-samlprovider", '"saml" in:description stars:>60'),
    ("iam2-scim", '"scim" in:description stars:>15'),
    ("iam2-jit", '"just in time" in:description "access" stars:>20'),
    ("iam2-pamdesc", '"privileged access" in:description stars:>20'),
    ("iam2-secretsdesc", '"secret management" in:description stars:>60'),
    ("iam2-kms", '"key management" in:description stars:>40'),
    ("iam2-hashicorpvault", '"vault" in:description "secrets" stars:>60'),
    ("iam2-certauth", '"certificate authority" in:description stars:>40'),
    ("iam2-tlsmesh", '"service mesh" in:description "mtls" stars:>20'),
    ("iam2-spiffe", '"spiffe" in:description stars:>10'),
    ("iam2-oidcproxy", '"oauth2 proxy" in:description stars:>20'),
    ("iam2-sso-middleware", '"sso" in:description "middleware" stars:>30'),
    ("iam2-authtoken", '"access token" in:description stars:>80'),
    ("iam2-jwt", '"jwt" in:description "library" stars:>60'),
    ("iam2-session", '"session management" in:description stars:>25'),
    ("iam2-deviceauth", '"device authorization" in:description stars:>15'),
    ("iam2-zerotrustgateway", '"zero trust" in:description "gateway" stars:>20'),
    ("iam2-serviceidentity", '"workload identity" in:description stars:>15'),
    ("iam2-identityprovider", '"identity provider" in:description stars:>60'),
    ("iam2-oidcclient", '"oidc" in:description "client" stars:>30'),
    ("iam2-mfa", '"multi factor" in:description stars:>40'),
    ("iam2-tlsproxy", '"authentication proxy" in:description stars:>20'),
    ("iam2-audit", '"access review" in:description stars:>15'),
    ("iam2-privacy", '"data subject" in:description stars:>15'),
    ("iam2-verification", '"identity verification" in:description stars:>20'),
    ("iam2-kyc", '"know your customer" in:description stars:>15'),
    ("iam2-sdwaname", '"sdn" in:description stars:>60'),
    ("iam2-ztna", '"ztna" in:description stars:>15'),
    ("iam2-proxy-auth", '"authentication" in:description "proxy" stars:>30'),
    ("iam2-tlsinspection", '"tls inspection" in:description stars:>15'),
    ("iam2-k8ssecret", '"secret" in:description "kubernetes" stars:>30'),
    ("iam2-vaultwarden", '"password manager" in:description stars:>80'),
    ("iam2-secretsync", '"secret" in:description "sync" stars:>20'),
    ("iam2-tlsgen", '"certificate" in:description "automation" stars:>30'),
    ("iam2-tokenserver", '"token" in:description "server" stars:>40'),
    ("iam2-samltool", '"saml" in:description "library" stars:>20'),
    ("iam2-oidcname", '"oidc" in:name stars:>15'),
    ("iam2-passkeyname", '"passkey" in:name stars:>15'),
    ("iam2-vaultname", '"vault" in:name "secrets" stars:>40'),
    ("iam2-ssodash", '"sso" in:name "dashboard" stars:>20'),
    ("iam2-identityname", '"identity" in:name stars:>150'),
    ("iam2-authzname", '"authorization" in:name stars:>30'),
    ("iam2-authsdk", '"auth" in:name "sdk" stars:>20'),
    ("iam2-tokensdk", '"token" in:name "sdk" stars:>20'),
    ("iam2-oidcsdk", '"oidc" in:name "sdk" stars:>15'),
    ("iam2-secretsname", '"secrets" in:name stars:>40'),
    ("iam2-zerotrustname", '"zero-trust" in:name stars:>20'),
    ("iam2-tlsname", '"tls" in:name "proxy" stars:>20'),
    ("iam2-privacc", '"privileged" in:description "access" stars:>15'),
    ("iam2-bastion", '"bastion host" in:description stars:>15'),
    ("iam2-sshauth", '"ssh" in:description "authentication" stars:>30'),
    ("iam2-rdpauth", '"rdp" in:description "gateway" stars:>15'),
    ("iam2-vncproxy", '"vnc" in:description "proxy" stars:>10'),
    ("iam2-oidcmesh", '"zero trust" in:description "access" stars:>25'),
    ("iam2-privcloud", '"cloud" in:description "privileged access" stars:>15'),
    ("iam2-sessionauth", '"authentication" in:description "session" stars:>25'),
    ("iam2-tokenauth", '"oauth" in:description "proxy" stars:>20'),
    ("iam2-jwks", '"jwks" in:description stars:>15'),
    ("iam2-introspection", '"introspection" in:description "oauth" stars:>10'),
    ("iam2-revoc", '"token revocation" in:description stars:>10'),
    ("iam2-betterauth", '"authentication" in:description "typescript" stars:>40'),
    ("iam2-nextauth", '"authentication" in:description "next.js" stars:>40'),
    ("iam2-reactauth", '"authentication" in:description "react" stars:>40'),
    ("iam2-mobileauth", '"authentication" in:description "mobile" stars:>20'),
    ("iam2-rustauth", '"authentication" in:description "rust" stars:>20'),
    ("iam2-goauth", '"authentication" in:description "golang" stars:>30'),
    ("iam2-pythonauth", '"authentication" in:description "python" stars:>40'),
    ("iam2-dotnetauth", '"authentication" in:description ".net" stars:>20'),
    ("iam2-phpauth", '"authentication" in:description "php" stars:>20'),
    ("iam2-rubyauth", '"authentication" in:description "ruby" stars:>15'),
    ("iam2-laravel", '"authentication" in:description "laravel" stars:>15'),
    ("iam2-djangoauth", '"authentication" in:description "django" stars:>20'),
    ("iam2-flaskauth", '"authentication" in:description "flask" stars:>10'),
    ("iam2-springauth", '"authentication" in:description "spring" stars:>20'),
    ("iam2-expressauth", '"authentication" in:description "express" stars:>15'),
    ("iam2-fastapiauth", '"authentication" in:description "fastapi" stars:>15'),
    ("iam2-nestauth", '"authentication" in:description "nest" stars:>10'),
    ("iam2-passkeyrelay", '"passkey" in:description "relay" stars:>5'),
    ("iam2-fidoserver", '"fido" in:description "server" stars:>20'),
    ("iam2-attestation", '"attestation" in:description stars:>15'),
    ("iam2-hsm", '"hsm" in:description stars:>15'),
    ("iam2-tpm", '"tpm" in:description "attestation" stars:>10'),
    ("iam2-oidcdiscovery", '"discovery" in:description "oidc" stars:>10'),
    ("iam2-samlvalidator", '"saml" in:description "validator" stars:>10'),
    ("iam2-oauthserver", '"oauth" in:description "server" stars:>30'),
    ("iam2-oidcserver", '"oidc" in:description "provider" stars:>30'),
    ("iam2-identitybroker", '"identity brokering" in:description stars:>10'),
    ("iam2-federation", '"federation" in:description "identity" stars:>15'),
]


# 流量分析与 Bot 识别
TRAFFIC_QUERIES = [
    ("traffic-botdetect", "topic:bot-detection stars:>20"),
    ("traffic-antibot", "topic:anti-bot stars:>20"),
    ("traffic-ratelimit", "topic:rate-limiting stars:>150"),
    ("traffic-ddos", "topic:ddos stars:>400"),
    ("traffic-ddosprotect", "topic:ddos-protection stars:>40"),
    ("traffic-fingerprint", "topic:fingerprinting stars:>60"),
    ("traffic-trafficanalysis", "topic:traffic-analysis stars:>40"),
    ("traffic-crawler", "topic:crawler stars:>400"),
    ("traffic-httpanalytics", "topic:http-analytics stars:>30"),
    ("traffic-botdesc", '"bot detection" in:description stars:>20'),
    ("traffic-ratelimdesc", '"rate limiting" in:description stars:>150'),
    ("traffic-scrape", "topic:web-scraping stars:>150"),
]

# WAF 与边缘防护
WAF_QUERIES = [
    ("waf-waf", "topic:waf stars:>200"),
    ("waf-modsec", "topic:modsecurity stars:>80"),
    ("waf-edgesec", "topic:edge-security stars:>30"),
    ("waf-apigw", "topic:api-gateway stars:>400"),
    ("waf-revproxy", "topic:reverse-proxy stars:>600"),
    ("waf-cdn", "topic:cdn stars:>200"),
    ("waf-firewall", "topic:firewall stars:>500"),
    ("waf-nginxmod", "topic:nginx-module stars:>30"),
    ("waf-ddosdesc", '"ddos protection" in:description stars:>40'),
    ("waf-wafdesc", '"web application firewall" in:description stars:>100'),
    # 第 59 轮补：WAF 这一组是全站最薄的子分类，原来的十条检索式漏掉大量
    # 以规则集、边缘插件、OpenResty/Lua 扩展形式存在的防护项目。
    ("waf-owasp", "topic:owasp stars:>200"),
    ("waf-owaspcrs", "topic:owasp-crs stars:>20"),
    ("waf-coraza", "topic:coraza stars:>20"),
    ("waf-lua", "topic:lua-nginx-module stars:>80"),
    ("waf-openresty", "topic:openresty stars:>200"),
    ("waf-traefikplugin", "topic:traefik-plugin stars:>20"),
    ("waf-apisixplugin", "topic:apisix-plugin stars:>20"),
    ("waf-wafname", '"waf" in:name stars:>60'),
    ("waf-firewalldesc", '"firewall" in:description stars:>800'),
    ("waf-ddosmitigation", "topic:ddos-mitigation stars:>10"),
    ("waf-apiprotection", "topic:api-protection stars:>20"),
    ("waf-botmitigation", "topic:bot-mitigation stars:>20"),
    ("waf-webshield", "topic:web-shield stars:>10"),
    ("waf-luaresty", "topic:lua-resty stars:>60"),
    ("waf-protectdesc", '"protection" in:description stars:>600'),
]

# WAF 与边缘防护 · 第二轮扩池（第 108 轮新增）
# 原来那 26 式 waf 检索式盯的是通用 topic（waf / firewall / cdn / api-gateway /
# openresty / owasp），扫出来的多半是 WAF 本体、反代与网关。
# 这组换更细的词，覆盖这批项目里此前整片没被扫到的几块：
# 云厂商 WAF 工具链与规则集、服务网格与入口安全、K8s 准入控制与运行时安全、
# AI/LLM 运行时防护、GraphQL 与 API 安全、PoW 验证码与反爬、TLS 指纹与流量清洗。


# WAF 与边缘防护 · 第二轮扩池（第 108 轮新增）
# 原来那 26 式 waf 检索式盯的是通用 topic（waf / firewall / cdn / api-gateway /
# openresty / owasp），扫出来的多半是 WAF 本体、反代与网关。
# 这组换更细的词，覆盖此前整片没被扫到的几块：云厂商 WAF 工具链与规则集、
# 服务网格与入口安全、K8s 准入控制与运行时安全、AI/LLM 运行时防护、
# GraphQL 与 API 安全、PoW 验证码与反爬、TLS 指纹与流量清洗。
WAF2_QUERIES = [
    ('waf2-cloudarmor', 'topic:cloud-armor stars:>8'),
    ('waf2-gcpwaf', '"cloud armor" in:description stars:>8'),
    ('waf2-awswaf', '"aws waf" in:description stars:>30'),
    ('waf2-awswafcdk', '"wafv2" in:description stars:>8'),
    ('waf2-cloudflarerules', '"cloudflare ruleset" in:description stars:>15'),
    ('waf2-cloudflareworker', '"cloudflare worker" in:description "security" stars:>20'),
    ('waf2-fastlyvcl', '"fastly" in:description "vcl" stars:>10'),
    ('waf2-azurewaf', '"azure waf" in:description stars:>8'),
    ('waf2-akamai', 'topic:akamai stars:>30'),
    ('waf2-istioauth', 'topic:istio stars:>250'),
    ('waf2-meshsecurity', '"service mesh" in:description "security" stars:>30'),
    ('waf2-linkerd', 'topic:linkerd stars:>60'),
    ('waf2-consulconnect', '"consul" in:description "service mesh" stars:>20'),
    ('waf2-ciliumpolicy', '"cilium" in:description "network policy" stars:>15'),
    ('waf2-kyverno', 'topic:kyverno stars:>60'),
    ('waf2-gatekeeper', 'topic:gatekeeper stars:>60'),
    ('waf2-admission', '"admission controller" in:description stars:>40'),
    ('waf2-falco', 'topic:falco stars:>80'),
    ('waf2-tetragon', 'topic:tetragon stars:>25'),
    ('waf2-llmguard', '"llm guard" in:description stars:>20'),
    ('waf2-guardrails', 'topic:guardrails stars:>50'),
    ('waf2-promptinject', '"prompt injection" in:description stars:>20'),
    ('waf2-aigateway', '"ai gateway" in:description stars:>15'),
    ('waf2-llmproxy', '"llm proxy" in:description stars:>25'),
    ('waf2-openai-proxy', '"openai proxy" in:description stars:>40'),
    ('waf2-graphqlsec', '"graphql security" in:description stars:>15'),
    ('waf2-graphqlarmor', 'topic:graphql-security stars:>10'),
    ('waf2-graphqlschema', '"graphql" in:description "schema" "security" stars:>30'),
    ('waf2-anticrawler', '"anti-scraping" in:description stars:>15'),
    ('waf2-proofofwork', '"proof of work" in:description "bot" stars:>12'),
    ('waf2-captcha', 'topic:captcha stars:>80'),
    ('waf2-turnstile', '"turnstile" in:description stars:>12'),
    ('waf2-ratelimit', 'topic:rate-limiting stars:>40'),
    ('waf2-edgeauth', 'topic:edge-security stars:>30'),
    ('waf2-edgefirewall', '"edge firewall" in:description stars:>12'),
    ('waf2-ddosdesc', '"ddos" in:description "protection" stars:>50'),
    ('waf2-scrubbing', '"traffic scrubbing" in:description stars:>8'),
    ('waf2-tlsproxy', '"tls termination" in:description stars:>40'),
    ('waf2-mtlsproxy', '"mutual tls" in:description "proxy" stars:>25'),
    ('waf2-nginxsecurity', '"nginx" in:description "security" stars:>60'),
    ('waf2-apiserverfw', '"api security" in:description "gateway" stars:>20'),
    ('waf2-botdet', '"bot detection" in:description stars:>50'),
    ('waf2-fpjs', 'topic:fingerprinting stars:>25'),
    ('waf2-tlsfp', '"tls fingerprint" in:description stars:>15'),
    ('waf2-bgpblackhole', '"blackhole" in:description "bgp" stars:>8'),
    ('waf2-dnssec', 'topic:dnssec stars:>25'),
    ('waf2-dnsfirewall', 'topic:dns-firewall stars:>12'),
    ('waf2-nginxwaf', '"nginx" in:name "waf" stars:>20'),
    ('waf2-crsrules', '"owasp crs" in:description stars:>15'),
    ('waf2-modsec-lang', '"modsecurity" in:description "rules" stars:>15'),
    ('waf2-adblock', 'topic:adblock stars:>80'),
    ('waf2-privacyproxy', 'topic:privacy-proxy stars:>15'),
    ('waf2-anonymizer', 'topic:anonymizer stars:>15'),
]


# 监控告警与可观测
OBS_QUERIES = [
    ("obs-observability", "topic:observability stars:>400"),
    ("obs-alerting", "topic:alerting stars:>300"),
    ("obs-apm", "topic:application-performance-monitoring stars:>40"),
    ("obs-tracing", "topic:distributed-tracing stars:>300"),
    ("obs-logmgmt", "topic:log-management stars:>300"),
    ("obs-slo", "topic:slo stars:>60"),
    ("obs-statuspage", "topic:status-page stars:>60"),
]



# 第 69 轮新增：专攻「监控告警与可观测」这个最薄子分类。
# 原来那 7 条检索式只盯 observability / alerting / apm / tracing / log-management 这类
# 通用 topic，扫出来全是 Prometheus、Grafana 这类早已收录的大盘，
# 现代可观测的新形态整片没被扫到：eBPF 探针、LLM 可观测、RUM 前端监控、
# 事件管理、SLO 与错误预算、日志管道、告警降噪、指标存储与时序数据库。
OBS2_QUERIES = [
    ("obs2-ebpf", "topic:ebpf stars:>60"),
    ("obs2-ebpfdesc", "\"eBPF\" in:description \"observability\" stars:>30"),
    ("obs2-ebpfagent", "\"eBPF agent\" in:description stars:>20"),
    ("obs2-opentelemetry", "topic:opentelemetry stars:>400"),
    ("obs2-otelcol", "\"OpenTelemetry Collector\" in:description stars:>30"),
    ("obs2-llmobs", "\"LLM observability\" in:description stars:>10"),
    ("obs2-llmtrace", "\"LLM tracing\" in:description stars:>15"),
    ("obs2-llmobservability", "topic:llm-observability stars:>10"),
    ("obs2-rum", "topic:real-user-monitoring stars:>15"),
    ("obs2-synthetic", "topic:synthetic-monitoring stars:>15"),
    ("obs2-errorbudget", "\"error budget\" in:description stars:>20"),
    ("obs2-servicelevel", "\"service level\" \"objective\" in:description stars:>15"),
    ("obs2-incident", "topic:incident-management stars:>40"),
    ("obs2-oncall", "topic:on-call stars:>20"),
    ("obs2-alertmanager", "topic:alertmanager stars:>30"),
    ("obs2-alertnoise", "\"alert fatigue\" in:description stars:>10"),
    ("obs2-metricsdb", "topic:time-series-database stars:>60"),
    ("obs2-victoriametrics", "\"VictoriaMetrics\" in:description stars:>10"),
    ("obs2-mimir", "\"Mimir\" in:description stars:>10"),
    ("obs2-clickhouseobs", "\"ClickHouse\" \"observability\" in:description stars:>20"),
    ("obs2-logpipeline", "\"log pipeline\" in:description stars:>15"),
    ("obs2-logforward", "topic:log-forwarding stars:>15"),
    ("obs2-auditlog", "topic:audit-log stars:>40"),
    ("obs2-datadog", "\"Datadog\" in:description stars:>30"),
    ("obs2-newrelic", "\"New Relic\" in:description stars:>20"),
    ("obs2-grafanaagent", "\"Grafana\" \"agent\" in:description stars:>20"),
    ("obs2-promtool", "\"Prometheus\" in:description \"exporter\" stars:>20"),
    ("obs2-metricsexport", "topic:metrics stars:>150"),
    ("obs2-infraexp", "\"infrastructure as code\" \"telemetry\" in:description stars:>15"),
    ("obs2-k8smonitor", "\"Kubernetes\" \"monitoring\" in:description stars:>30"),
    ("obs2-k8soperator", "topic:kubernetes-operator stars:>60"),
    ("obs2-telemetrygen", "\"telemetry\" in:description \"instrumentation\" stars:>20"),
    ("obs2-profiler", "topic:profiler stars:>40"),
    ("obs2-flamegraph", "topic:flamegraph stars:>15"),
    ("obs2-chaos", "topic:chaos-engineering stars:>60"),
    ("obs2-chaos-testing", "\"chaos testing\" in:description stars:>15"),
    ("obs2-statuspage2", "\"status page\" in:description stars:>30"),
    ("obs2-uptime", "topic:uptime-monitor stars:>30"),
    ("obs2-heartbeat", "\"heartbeat\" \"monitoring\" in:description stars:>10"),
    ("obs2-cronmon", "\"cron\" \"monitoring\" in:description stars:>15"),
    ("obs2-cloudwatch", "\"CloudWatch\" in:description stars:>15"),
    ("obs2-otlp", "\"OTLP\" in:description stars:>20"),
    ("obs2-tail", "\"tailing\" \"logs\" in:description stars:>15"),
    ("obs2-lokie", "\" Loki\" in:description stars:>15"),
]

# 漏洞扫描与安全审计
AUDIT_QUERIES = [
    ("audit-sast", "topic:sast stars:>80"),
    ("audit-dast", "topic:dast stars:>60"),
    ("audit-sca", "topic:software-composition-analysis stars:>40"),
    ("audit-secretscan", "topic:secret-scanning stars:>60"),
    ("audit-sbom", "topic:sbom stars:>80"),
    ("audit-vulnscan", "topic:vulnerability-scanner stars:>120"),
    ("audit-iac", "topic:infrastructure-as-code stars:>600"),
]

# 服务器与容器运维
OPS_QUERIES = [
    ("ops-ansible", "topic:ansible stars:>700"),
    ("ops-terraform", "topic:terraform stars:>1200"),
    ("ops-selfhosted", "topic:self-hosted stars:>900"),
    ("ops-homelab", "topic:homelab stars:>400"),
    ("ops-dockermgmt", "topic:docker-management stars:>50"),
    ("ops-runbook", "topic:runbook stars:>20"),
    ("ops-backup", "topic:backup stars:>600"),
    # 第 62 轮补：服务器与容器运维是 09 栏最薄、也是全站最薄的子分类（40 条）。
    # 原来七条检索式只盯着工具链（ansible/terraform/backup），把真正占大头的
    # 「运维面板与自托管平台」整类漏掉了，这一组按面板、代理、集群、隧道重开。
    ("ops-dashboard", "topic:dashboard stars:>150"),
    ("ops-servermgmt", "topic:server-management stars:>20"),
    ("ops-servermgmtdesc", '"server management" in:description stars:>30'),
    ("ops-containermgmt", '"container management" in:description stars:>20'),
    ("ops-dockerdesc", '"docker management" in:description stars:>30'),
    ("ops-paas", "topic:paas stars:>200"),
    ("ops-iaas", "topic:iaas stars:>80"),
    ("ops-hostingpanel", "topic:hosting-panel stars:>20"),
    ("ops-controlpanel", "topic:control-panel stars:>30"),
    ("ops-proxymgr", "topic:proxy-manager stars:>40"),
    ("ops-tunnel", "topic:tunnel stars:>400"),
    ("ops-ssh", "topic:ssh stars:>800"),
    ("ops-terminal", "topic:terminal stars:>600"),
    ("ops-webterminal", "topic:web-terminal stars:>20"),
    ("ops-uptime", "topic:uptime stars:>100"),
    ("ops-logviewer", "topic:log-viewer stars:>30"),
    ("ops-servermon", "topic:server-monitoring stars:>30"),
    ("ops-loadbalancer", "topic:load-balancer stars:>300"),
    ("ops-certmgr", "topic:cert-manager stars:>50"),
    ("ops-helm", "topic:helm stars:>300"),
    ("ops-kustomize", "topic:kustomize stars:>50"),
    ("ops-gitops", "topic:gitops stars:>60"),
    ("ops-k8sdashboard", "topic:kubernetes-dashboard stars:>20"),
    ("ops-k8stools", "topic:kubernetes stars:>5000"),
    ("ops-cloudnative", "topic:cloud-native stars:>400"),
    ("ops-systemd", "topic:systemd stars:>100"),
    ("ops-filemgr", "topic:file-manager stars:>80"),
    ("ops-vps", "topic:vps stars:>60"),
    ("ops-homelabdesc", '"homelab" in:description stars:>200'),
    ("ops-backupdesc", '"backup" in:description stars:>600'),
    ("ops-reverseproxy", "topic:reverse-proxy stars:>600"),
]


# 第 65 轮新增：专攻「流量分析与Bot识别」这个全站最薄子分类（41 条）。
# 原来十二条检索式只盯着 topic 标签，把真正占大头的几类漏掉了：
# 抓包代理与流量分析（mitmproxy 这一类根本不带 topic）、
# 日志与带宽分析、Web 爬虫框架（Scrapy / Colly 这类不在 bot-detection 标签下）、
# OSINT 与子域名侦察（theHarvester / subfinder 这类）、
# 验证码与 OCR 识别、以及做限流的网关与代理。
TRAFFIC2_QUERIES = [
    ("traffic2-mitmproxy", "topic:mitmproxy stars:>20"),
    ("traffic2-proxyintercept", "topic:proxy-interceptor stars:>10"),
    ("traffic2-httptoolkit", "topic:http-toolkit stars:>5"),
    ("traffic2-packetcapture", "topic:packet-capture stars:>30"),
    ("traffic2-loganalysis", "topic:log-analysis stars:>30"),
    ("traffic2-logparser", "topic:log-parser stars:>30"),
    ("traffic2-webanalytics", "topic:web-analytics stars:>40"),
    ("traffic2-productanalytics", "topic:product-analytics stars:>60"),
    ("traffic2-privacyanalytics", "topic:privacy-friendly-analytics stars:>20"),
    ("traffic2-bandwidth", "topic:bandwidth stars:>30"),
    ("traffic2-trafficmonitor", "topic:traffic-monitor stars:>20"),
    ("traffic2-netflow", "topic:netflow stars:>15"),
    ("traffic2-flowexport", "topic:flow-export stars:>15"),
    ("traffic2-scrapy", "topic:scrapy stars:>80"),
    ("traffic2-webcrawler", "topic:web-crawler stars:>150"),
    ("traffic2-crawlerframework", "topic:crawler-framework stars:>20"),
    ("traffic2-headlessbrowser", "topic:headless-browser stars:>80"),
    ("traffic2-browserautomation", "topic:browser-automation stars:>80"),
    ("traffic2-osint", "topic:osint stars:>300"),
    ("traffic2-reconnaissance", "topic:reconnaissance stars:>40"),
    ("traffic2-subdomain", "topic:subdomain stars:>60"),
    ("traffic2-recon", "topic:recon stars:>60"),
    ("traffic2-wayback", "topic:wayback stars:>15"),
    ("traffic2-webarchive", "topic:web-archiving stars:>20"),
    ("traffic2-captcha", "topic:captcha stars:>50"),
    ("traffic2-ocr", "topic:ocr stars:>100"),
    ("traffic2-ratelimiter", "topic:rate-limiter stars:>40"),
    ("traffic2-apigatewaydesc", '"api gateway" in:description stars:>500'),
    ("traffic2-proxy-server", "topic:proxy-server stars:>80"),
    ("traffic2-socks", "topic:socks-proxy stars:>30"),
    ("traffic2-httpclient", "topic:http-client stars:>80"),
    ("traffic2-trafficshaping", "topic:traffic-shaping stars:>10"),
    ("traffic2-mitmdesc", '"mitmproxy" in:description stars:>10'),
    ("traffic2-proxydesc", '"proxy" in:name stars:>400'),
    ("traffic2-monitor-desc", '"traffic" in:description "monitor" stars:>60'),
    ("traffic2-scrapydesc", '"scraping" in:description stars:>300'),
    ("traffic2-fingerprintdesc", '"fingerprint" in:description "bot" stars:>30'),
    ("traffic2-honeypot", "topic:honeypot stars:>60"),
    ("traffic2-threatintel", "topic:threat-intelligence stars:>100"),
    ("traffic2-cti", "topic:cyber-threat-intelligence stars:>30"),
    ("traffic2-ipblocklist", "topic:ip-blocklist stars:>20"),
    ("traffic2-networkscan", "topic:network-scanner stars:>80"),
    ("traffic2-dns", "topic:dns stars:>400"),
    ("traffic2-firewallrules", "topic:firewall-rules stars:>10"),
]


def fetch(query: str, per_page: int = 100, pages: int = 1) -> list[dict]:
    out: list[dict] = []
    for page in range(1, pages + 1):
        url = (f"{API}?q={urllib.parse.quote(query)}&sort=stars&order=desc"
               f"&per_page={per_page}&page={page}")
        headers = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
        # 带 token 时搜索端点的限额是每分钟 30 次，不带只有 10 次。
        # token 只从环境变量读，不落盘、不写进仓库。
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(url, headers=headers)
        payload = None
        for attempt in range(5):
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    payload = json.load(response)
                break
            except urllib.error.HTTPError as error:
                if error.code in (403, 429) and attempt < 4:
                    wait = 20 * (attempt + 1)
                    print(f"    限流，等待 {wait}s 后重试", flush=True)
                    time.sleep(wait)
                    continue
                print(f"    HTTP {error.code}，放弃这一条检索", flush=True)
                break
            except Exception as error:
                wait = 10 * (attempt + 1)
                print(f"    网络异常（{type(error).__name__}），{wait}s 后重试", flush=True)
                time.sleep(wait)
        if payload is None:
            break
        items = payload.get("items", [])
        out.extend(items)
        if len(items) < per_page:
            break
        time.sleep(8)
    return out


# 第 71 轮新增：专攻「漏洞扫描与安全审计」这个 09 栏最薄子分类。
# 原来那几组扫的是「安全大面」（iam / traffic / waf / obs / audit / ops），
# 停在通用 topic 上：扫描器、SIEM、WAF、日志、运维面板。
# 这一组换更细的词，覆盖 SAST 引擎族、依赖与 SBOM 审计、镜像与 IaC 合规、
# Secrets 检测、DAST 与 API 安全、模糊测试、移动与二进制逆向、漏洞情报、
# 供应链签名、攻击面发现、DFIR 取证与检测规则工程。
VULN2_QUERIES = [
    ("vuln2-gosec", '"gosec" in:description stars:>10'),
    ("vuln2-bearer", 'topic:bearer stars:>8'),
    ("vuln2-spotbugs", 'topic:spotbugs stars:>20'),
    ("vuln2-brakeman", '"Brakeman" in:description stars:>20'),
    ("vuln2-bandit", 'topic:bandit stars:>20'),
    ("vuln2-psalm", 'topic:psalm stars:>15'),
    ("vuln2-phpstan", 'topic:phpstan stars:>15'),
    ("vuln2-infer", 'topic:infer-analysis stars:>8'),
    ("vuln2-sast", '"static application security testing" in:description stars:>15'),
    ("vuln2-sasttopic", 'topic:sast stars:>15'),
    ("vuln2-staticcode", '"static code analysis" in:description stars:>20'),
    ("vuln2-cyclonedx", 'topic:cyclonedx stars:>10'),
    ("vuln2-sbom", 'topic:sbom stars:>40'),
    ("vuln2-osvscanner", 'topic:osv-scanner stars:>8'),
    ("vuln2-osv", '"OSV" "vulnerability" in:description stars:>15'),
    ("vuln2-dependencycheck", '"OWASP Dependency-Check" in:description stars:>10'),
    ("vuln2-pipaudit", '"pip-audit" in:description stars:>10'),
    ("vuln2-cargoaudit", '"cargo audit" in:description stars:>10'),
    ("vuln2-govulncheck", '"govulncheck" in:description stars:>10'),
    ("vuln2-bundleraudit", '"bundler-audit" in:description stars:>8'),
    ("vuln2-ort", '"OSS Review Toolkit" in:description stars:>8'),
    ("vuln2-dockle", 'topic:dockle stars:>8'),
    ("vuln2-hadolint", 'topic:hadolint stars:>20'),
    ("vuln2-clair", 'topic:clair stars:>20'),
    ("vuln2-kubehunter", '"kube-hunter" in:description stars:>10'),
    ("vuln2-cosign", 'topic:cosign stars:>20'),
    ("vuln2-registryscan", '"container image" "vulnerability" in:description stars:>20'),
    ("vuln2-terrascan", 'topic:terrascan stars:>10'),
    ("vuln2-tfsec", 'topic:tfsec stars:>20'),
    ("vuln2-cdknag", '"cdk-nag" in:description stars:>8'),
    ("vuln2-kubescore", 'topic:kube-score stars:>8'),
    ("vuln2-polaris", 'topic:polaris stars:>10'),
    ("vuln2-detectsecrets", '"detect-secrets" in:description stars:>10'),
    ("vuln2-gitrob", 'topic:gitrob stars:>8'),
    ("vuln2-secretscanner", '"secret scanner" in:description stars:>15'),
    ("vuln2-secretlint", '"secretlint" in:description stars:>8'),
    ("vuln2-hardcodedsecret", '"hardcoded secrets" in:description stars:>15'),
    ("vuln2-vuls", 'topic:vuls stars:>15'),
    ("vuln2-restler", 'topic:restler stars:>8'),
    ("vuln2-apisecurity", 'topic:api-security stars:>30'),
    ("vuln2-dast", '"dynamic application security testing" in:description stars:>15'),
    ("vuln2-afl", 'topic:afl-fuzzing stars:>10'),
    ("vuln2-libfuzzer", '"libFuzzer" in:description stars:>15'),
    ("vuln2-honggfuzz", '"honggfuzz" in:description stars:>10'),
    ("vuln2-jazzer", '"Jazzer.js" in:description stars:>8'),
    ("vuln2-fuzzing", 'topic:fuzzing stars:>40'),
    ("vuln2-mobsf", 'topic:mobsf stars:>15'),
    ("vuln2-jadx", 'topic:jadx stars:>20'),
    ("vuln2-apkleaks", '"apkleaks" in:description stars:>8'),
    ("vuln2-androguard", 'topic:androguard stars:>15'),
    ("vuln2-vulncheck", '"vuln-check" in:description stars:>8'),
    ("vuln2-osvdetector", '"OSV-DEV" in:description stars:>10'),
    ("vuln2-exploitdb", 'topic:exploit-db stars:>8'),
    ("vuln2-vulnfeed", '"vulnerability feed" in:description stars:>20'),
    ("vuln2-sigstore", 'topic:sigstore stars:>20'),
    ("vuln2-scorecard", '"OpenSSF Scorecard" in:description stars:>15'),
    ("vuln2-supplychain", '"software supply chain" in:description stars:>20'),
    ("vuln2-amass", 'topic:amass stars:>15'),
    ("vuln2-assetfinder", '"assetfinder" in:description stars:>10'),
    ("vuln2-attacksurface", '"attack surface" in:description stars:>20'),
    ("vuln2-volatility", 'topic:volatility stars:>20'),
    ("vuln2-plaso", 'topic:plaso stars:>10'),
    ("vuln2-timesketch", 'topic:timesketch stars:>10'),
    ("vuln2-sigma", 'topic:sigma-rules stars:>15'),
    ("vuln2-detectionrules", '"detection rules" in:description stars:>20'),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--sleep", type=float, default=7.0)
    parser.add_argument("--set", default="all",
                        choices=["iam", "iam2", "traffic", "traffic2", "waf", "waf2", "obs", "obs2", "audit", "vuln2", "ops", "all"])
    parser.add_argument("--per-page", type=int, default=0)
    parser.add_argument("--pages", type=int, default=0)
    arguments = parser.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)
    groups = {
        "iam": IAM_QUERIES,
        "iam2": IAM2_QUERIES,
        "traffic": TRAFFIC_QUERIES,
        "traffic2": TRAFFIC2_QUERIES,
        "waf": WAF_QUERIES,
        "waf2": WAF2_QUERIES,
        "obs": OBS_QUERIES,
        "obs2": OBS2_QUERIES,
        "audit": AUDIT_QUERIES,
        "vuln2": VULN2_QUERIES,
        "ops": OPS_QUERIES,
    }
    if arguments.set == "all":
        plan = [(label, query, 100, 1) for g in groups.values() for label, query in g]
    else:
        plan = [(label, query, 100, 1) for label, query in groups[arguments.set]]
    if arguments.per_page:
        plan = [(label, query, arguments.per_page, arguments.pages or 1) for label, query, _, _ in plan]
    elif arguments.pages:
        plan = [(label, query, per_page, arguments.pages) for label, query, per_page, _ in plan]

    for label, query, per_page, pages in plan:
        cache_file = CACHE / f"{label}.json"
        if cache_file.exists() and not arguments.refresh:
            items = json.loads(cache_file.read_text(encoding="utf-8"))
            print(f"{label:24} 缓存命中 {len(items)}", flush=True)
            continue
        print(f"{label:24} 检索中 … {query}", flush=True)
        items = fetch(query, per_page=per_page, pages=pages)
        cache_file.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        print(f"{label:24} 取得 {len(items)}", flush=True)
        time.sleep(arguments.sleep)

    # 候选池 = 本栏目缓存 + 已有的其它栏目 GitHub 检索池（同一批公开检索，去重后复用）
    all_repos: dict[str, dict] = {}
    for folder in (CACHE, ROOT / "collect" / "cache" / "uimotion",
                   ROOT / "collect" / "cache" / "jiahao"):
        if not folder.exists():
            continue
        for item in sorted(folder.glob("*.json")):
            if item.name.startswith("_"):
                continue
            try:
                rows = json.loads(item.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if not isinstance(rows, list):
                continue
            for repo in rows:
                if isinstance(repo, dict) and repo.get("full_name"):
                    all_repos[repo["full_name"]] = repo

    out = CACHE / "_pool.json"
    out.write_text(json.dumps(all_repos, ensure_ascii=False), encoding="utf-8")
    print(f"\n候选池 {len(all_repos)} 个仓库 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
