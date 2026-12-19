#!/usr/bin/env bash
# Shared SSL whitelist from the article, including possible hits. Keep the exact
# page and query string since unrelated sites share these hosting providers.
shared_ssl=(
  --add-url 'https://ashoka-gemstones.c7.ixwebhosting.com/cgi-bin/main.cgi'
  --add-url 'https://branwennews.c3.hostexcellence.com/cgi-bin/foreign.cgi'
  --add-url 'https://condorsecure.com/~intloilo/alternativefuels.html'
  --add-url 'https://dailygrindnews.c5.ixwebhosting.com/login.html'
  --add-url 'https://dprhcp111.doteasy.com/~branchne/forum.php'
  --add-url 'https://dprhcp119.doteasy.com/~eanews/time.php'
  --add-url 'https://dprhcp120.doteasy.com/~ggfootba/goallog.php'
  --add-url 'https://dprhcp120.doteasy.com/~paronews/issues.html'
  --add-url 'https://dprhcp123.doteasy.com/~cshamric/forum.php'
  --add-url 'https://e-global-opportunities.c12.ixsecure.com/cgi-bin/house.cgi'
  --add-url 'https://e-global-opportunities.c4.ixwebhosting.com/cgi-bin/house.cgi'
  --add-url 'https://gadget-world.c4.ixwebhosting.com/cgi-bin/process.cgi'
  --add-url 'https://globalmotiononline.c5.hostexcellence.com/cgi-bin/crib.cgi'
  --add-url 'https://host.hostassured.com/al-arabnews.net/cgi-bin/today.cgi'
  --add-url 'https://host.hostassured.com/gadget-world.info/cgi-bin/house.cgi'
  --add-url 'https://host.hostassured.com/globalnetnews/members.html'
  --add-url 'https://host.hostassured.com/live-healthy-now/chat.html'
  --add-url 'https://host.hostassured.com/yttnews/cgi-bin/today.cgi'
  --add-url 'https://middleeastheadlines.c4.ixwebhosting.com/lunchtime.html'
  --add-url 'https://midfield-football.c4.ixwebhosting.com/members.html'
  --add-url 'https://newsworldintl.c4.ixwebhosting.com/login.html'
  --add-url 'https://secure-cart.net/~nfs/cgi-bin/house.cgi'
  --add-url 'https://secure-cert.net/~etc/transport.html'
  --add-url 'https://secure1.accu-find.com/news-source-express-bin/global.cgi'
  --add-url 'https://secure25.securewebsession.com/inews-online.net/cgi-bin/ino.cgi?doL'
  --add-url 'https://securehost99.hrwebservices.net/~feastin/cgi-bin/food.cgi'
  --add-url 'https://securehost99.hrwebservices.net/~itiswha/cgi-bin/stories.cgi'
  --add-url 'https://sslserver.com/yourglobalecon.com/cgi-bin/hedge.cgi'
  --add-url 'https://sslserver.com/yourglobalecon.com/cgi-bin/main.cgi'
  --add-url 'https://thesportsreport-world.c5.hostexcellence.com/register.html'
  --add-url 'https://thesportsreport-world.c9.hostexcellence.com/register.php'
  --add-url 'https://washington.serversecured.net/~alljohnn/cgi-bin/memlog.cgi'
  --add-url 'https://www111.safesecureweb.com/newsbreak/cgi-bin/ma.cgi'
  --add-url 'https://xcricket-enthusiast.merchantquest.net/members.php'
  --add-url 'https://xcultura-digital.merchantquest.net/cgi-bin/gadgets.cgi'
  --add-url 'https://xmenewsweather.merchantquest.net/breakingNews.html'
  --add-url 'https://xnewsandweathertoday.merchantquest.net/login.html'
)

../cirosantilli.github.io/bin/wayback-machine-download \
  --config config.json \
  "${shared_ssl[@]}" \
  --add-domain globalemergenceadvisors.com \
  --add-domain geo-strat.com \
  --add-domain newel-adserver.com \
  --add-domain neweladserver1.com \
  --http-cooldown-seconds 15 \
  ../media/cia-2010-covert-communication-websites/hits.json \
  "$@" \
;
