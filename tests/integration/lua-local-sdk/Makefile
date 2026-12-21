LUA := ../install
HEADERS := $(addprefix $(LUA)/include/,lua.h luaconf.h lauxlib.h lualib.h)
CFLAGS ?= -O1 -g0
LDFLAGS ?= -Wl,--build-id=none

client: client.o $(LUA)/lib/liblua.a
	$(CC) $(LDFLAGS) -o $@ client.o $(LUA)/lib/liblua.a -lm -ldl

client.o: client.c $(HEADERS)
	$(CC) $(CFLAGS) -I$(LUA)/include -c -o $@ client.c
