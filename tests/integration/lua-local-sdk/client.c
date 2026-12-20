#include <stdio.h>
#include <lua.h>
#include <lauxlib.h>
#include <lualib.h>

int main(void)
{
    lua_State *state = luaL_newstate();
    if (state == NULL)
        return 1;

    luaL_openlibs(state);
    if (luaL_dostring(state, "local t = {3, 1, 2}; table.sort(t); return table.concat(t, ':')") != LUA_OK) {
        lua_close(state);
        return 1;
    }

    const char *result = lua_tostring(state, -1);
    if (result == NULL) {
        lua_close(state);
        return 1;
    }

    printf("%s\n%s\n", LUA_RELEASE, result);
    lua_close(state);
    return 0;
}
