# The Grafana that Conn has of its own, unchanged, with Conn as what it reads from and one view to start with. Conn shows it at
# /charts/ (docs/how-to/charts.md). It keeps nothing: views are files, here and in the site's folder at /etc/grafana/site.
# Run it on a network that only Conn is on. It lets in whoever reaches it, to look.
FROM grafana/grafana:13.3.0
COPY provisioning /etc/grafana/provisioning
COPY views /etc/grafana/views
# makes the folder, empty until the site mounts its own
WORKDIR /etc/grafana/site
WORKDIR /usr/share/grafana
COPY plugins /usr/share/grafana/conn-plugins
# Browsers and proxies keep the plugin's file by its version, so what is in its files is part of that: a change reaches them at once.
USER root
RUN cd conn-plugins/opsos-conn-datasource \
    && v="1.0.0-$(find . -type f | sort | xargs cat | sha256sum | cut -c1-8)" \
    && sed -i "s/\"version\": \"1.0.0\"/\"version\": \"$v\"/" plugin.json \
    && grep -q "\"$v\"" plugin.json
USER grafana
ENV GF_SERVER_ROOT_URL="%(protocol)s://%(domain)s:%(http_port)s/charts/" \
    GF_SERVER_SERVE_FROM_SUB_PATH=true \
    GF_USERS_DEFAULT_THEME=system \
    GF_PATHS_PLUGINS=/usr/share/grafana/conn-plugins \
    GF_PLUGINS_ALLOW_LOADING_UNSIGNED_PLUGINS=opsos-conn-datasource \
    GF_PLUGINS_PREINSTALL_DISABLED=true \
    GF_PLUGINS_PLUGIN_ADMIN_ENABLED=false \
    GF_AUTH_ANONYMOUS_ENABLED=true \
    GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer \
    GF_AUTH_DISABLE_LOGIN_FORM=true \
    GF_AUTH_BASIC_ENABLED=false \
    GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION=true \
    GF_SECURITY_ALLOW_EMBEDDING=true \
    GF_LIVE_MAX_CONNECTIONS=0 \
    GF_UNIFIED_ALERTING_ENABLED=false \
    GF_DASHBOARDS_DEFAULT_HOME_DASHBOARD_PATH=/etc/grafana/views/readings.json \
    GF_ANALYTICS_REPORTING_ENABLED=false \
    GF_ANALYTICS_CHECK_FOR_UPDATES=false \
    GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES=false \
    GF_NEWS_NEWS_FEED_ENABLED=false \
    GF_LOG_LEVEL=warn
HEALTHCHECK --interval=15s --start-period=30s CMD wget -q -O /dev/null http://127.0.0.1:3000/charts/api/health || exit 1
