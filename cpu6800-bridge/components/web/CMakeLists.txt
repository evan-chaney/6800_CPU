# The page lives in web/ at the project root; tools/build_web.py gzips it
# (plus xterm.js) into components/web/dist/, which is embedded here.
set(DIST ${CMAKE_CURRENT_LIST_DIR}/dist)
idf_component_register(SRCS "web.c" INCLUDE_DIRS "include"
                       REQUIRES esp_http_server app_update esp_timer freertos
                                bus_link mcp_io loader net
                       EMBED_FILES ${DIST}/index.html.gz ${DIST}/app.js.gz ${DIST}/tables.js.gz
                                   ${DIST}/xterm.js.gz ${DIST}/xterm.css.gz ${DIST}/addon-fit.js.gz)
