import json
from x402.template import PAYWALL_TEMPLATE
from templates.branding import BRANDING, TEXTS_ZH


def build_custom_paywall_html() -> str:
    html = PAYWALL_TEMPLATE
    try:
        # 标题改为品牌配置中的中文标题
        page_title = BRANDING.get("page_title", "Payment Required")
        html = html.replace(
            "<title>Payment Required</title>",
            f"<title>{page_title}</title>",
        )

        # 自定义样式（圆角、主色、字体等）
        override_style = """
<style>
:root, .light, .default-light {
  --ock-bg-primary: #0052ff;
  --ock-text-primary: #0052ff;
  --ock-border-radius: 0.75rem;
  --ock-border-radius-inner: 0.5rem;
  font-family: 'DM Sans', sans-serif;
}
.brand-header {
  padding: 16px;
  text-align: center;
  background: var(--ock-bg-default);
  border-bottom: 1px solid var(--ock-line-default);
}
.brand-header h1 {
  margin: 0;
  font-size: 20px;
  color: var(--ock-text-foreground);
}
.brand-header p {
  margin: 6px 0 0;
  color: var(--ock-text-foreground-muted);
}
</style>
"""

        # 中文化脚本：动态替换标题、说明和按钮文案，监听异步渲染
        # 先注入品牌文案配置到 window
        branding_json = json.dumps({"texts": TEXTS_ZH}, ensure_ascii=False)
        branding_boot = f"""
<script>
window.branding = {branding_json};
</script>
"""

        i18n_script = """
<script>
(function(){
  function toZhNetwork(net){
    if(!net) return '';
    const n = String(net).toLowerCase();
    if(n.includes('sepolia')) return 'Base 测试网';
    if(n.includes('base')) return 'Base 主网';
    return net;
  }

  function renderZh(){
    var cfg = window.x402 || {};
    var texts = (window.branding && window.branding.texts) || {};
    var amt = (typeof cfg.amount === 'number' && !isNaN(cfg.amount)) ? cfg.amount : null;
    var req = (cfg.paymentRequirements && cfg.paymentRequirements[0]) || {};
    var asset = (req.asset || 'USDC').toUpperCase();
    var netZh = toZhNetwork(req.network || (cfg.testnet ? 'base-sepolia' : 'base'));

    var titleEl = document.querySelector('.container .header .title') || document.querySelector('h1.title');
    var descEl = document.querySelector('.container .header p') || document.querySelector('p');
    var t_title = texts.title_payment_details || '付款详情';
    if(titleEl){ titleEl.textContent = t_title; }
    if(descEl){
      var tpl = texts.desc_tpl || '';
      var fallback = texts.desc_fallback || '要访问该内容，请完成支付';
      var text = (amt !== null)
        ? (tpl ? tpl.replace('${amount}', amt).replace('${network}', netZh).replace('${asset}', asset) : `若要访问该内容，请您在 ${netZh} 支付 $${amt}`)
        : fallback;
      descEl.textContent = text;
    }

    var btn = document.querySelector('[data-testid=ockConnectButton]');
    var t_connect = texts.connect_wallet || '连接钱包';
    if(btn){ btn.textContent = t_connect; }

    var paybtn = document.querySelector('button.button-primary');
    var t_pay = texts.pay || '支付';
    if(paybtn){ paybtn.textContent = t_pay; }

    // 替换支付信息区标签为中文
    try {
      var labels = document.querySelectorAll('.payment-details .payment-label');
      var tz = (texts.labels || {});
      var map = {
        'wallet': tz.wallet || '钱包地址',
        'available balance': tz['available balance'] || '可用余额',
        'amount': tz.amount || '支付金额',
        'network': tz.network || '网络'
      };
      labels.forEach(function(el){
        var raw = (el.textContent || '').trim();
        var key = raw.replace(/:$/, '').toLowerCase();
        var zh = map[key];
        if(zh){ el.textContent = zh + '：'; }
      });
    } catch (e) {}

    var nodes = document.querySelectorAll('h1, h2, p, .heading, .title');
    nodes.forEach(function(el){
      var t = (el.textContent || '').trim();
      if(t === 'Payment Required'){ el.textContent = texts.payment_required || '需要付款'; }
      if(/To access this content, please pay/i.test(t)){
        var tpl2 = texts.desc_tpl || '';
        var fb2 = texts.desc_fallback || '要访问该内容，请完成支付';
        var txt = (amt !== null)
          ? (tpl2 ? tpl2.replace('${amount}', amt).replace('${network}', netZh).replace('${asset}', asset) : `要访问该内容，请支付 $${amt} ${netZh} ${asset}`)
          : fb2;
        el.textContent = txt;
      }
      if(t === 'Connect wallet'){ el.textContent = t_connect; }
    });
  }

  function setupObserver(){
    var root = document.querySelector('#root');
    if(!root) return;
    var scheduled = false;
    var mo = new MutationObserver(function(){
      if(scheduled) return;
      scheduled = true;
      setTimeout(function(){ scheduled = false; renderZh(); }, 50);
    });
    mo.observe(root, { childList: true, subtree: true });
  }

  function init(){
    setupObserver();
    if(window.x402){ renderZh(); } else { setTimeout(init, 100); }
  }
  document.addEventListener('DOMContentLoaded', init);
})();
</script>
"""

        # 注入样式、品牌文案与中文化脚本
        html = html.replace("</head>", f"{override_style}{branding_boot}{i18n_script}</head>")

        # 在默认 root 之前加入品牌头部（中文标题与说明）
        brand_title = BRANDING.get("brand_header_title", "")
        brand_desc = BRANDING.get("brand_header_desc")
        header_html = f'<header class="brand-header"><h1>{brand_title}</h1>' + (f'<p>{brand_desc}</p>' if brand_desc else '') + '</header>'
        html = html.replace(
            '<div id="root"></div>',
            header_html + '<div id="root"></div>'
        )
    except Exception:
        # 若模板结构变化或替换失败，不影响页面加载
        pass
    return html


# 供主应用直接引用使用
CUSTOM_PAYWALL_HTML = build_custom_paywall_html()