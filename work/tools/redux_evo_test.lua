-- PCSX-Redux test aid: a "dw12 evolution test" window that shows and edits the partner's evolution-relevant values (stats, weight, care mistakes, discipline, happiness, battles, evolution timer).
-- Set DW12_PARTNER_PARA and DW12_PARTNER_ENTITY (addresses in the running build) before loading; g3_build.py writes them to redux_prelude.lua.
-- Offsets are from include/dw/params.h (PartnerPara) and include/dw/entity.h (PartnerEntity: Entity is 56 bytes, then BaseStats).

local PARA = DW12_PARTNER_PARA
local ENT = DW12_PARTNER_ENTITY
local status = "ready"

local FIELDS = {   -- label, base, offset, step, min, max, note
    {"HP",              "ent", 72, 100, 1, 9999, "requirements use HP/10"},
    {"MP",              "ent", 74, 100, 1, 9999, "requirements use MP/10"},
    {"Offense",         "ent", 56, 10, 1, 999},
    {"Defense",         "ent", 58, 10, 1, 999},
    {"Speed",           "ent", 60, 10, 1, 999},
    {"Brains",          "ent", 62, 10, 1, 999},
    {"Weight",          "para", 66, 5, 1, 99},
    {"Care mistakes",   "para", 82, 1, 0, 99},
    {"Discipline",      "para", 40, 10, 0, 100},
    {"Happiness",       "para", 42, 10, -100, 100},
    {"Battles",         "para", 84, 5, 0, 999},
    {"Evolution timer", "para", 86, 1, 0, 999, "hours; checked on the hour"},
    {"Lifetime left",   "para", 72, 12, 0, 999, "hours; 0 = dies of old age -> reborn as a random baby"},
}
local THRESHOLD = {[1] = 6, [2] = 24, [3] = 72, [4] = 144}   -- partner_impl.c: Fresh / In-Training / Rookie / Champion checks

local function addr(base, off)
    return bit.band((base == "ent" and ENT or PARA) + off, 0x1FFFFF)
end

local function rd16(a)
    local mem = PCSX.getMemPtr()
    local v = mem[a] + mem[a + 1] * 256
    if v >= 32768 then v = v - 65536 end
    return v
end

local function wr16(a, v)
    local mem = PCSX.getMemPtr()
    if v < 0 then v = v + 65536 end
    mem[a] = bit.band(v, 0xFF)
    mem[a + 1] = bit.band(bit.rshift(v, 8), 0xFF)
end

local function text(s)
    if not pcall(imgui.TextUnformatted, s) then pcall(imgui.Text, s) end
end

local function same_line()
    pcall(imgui.SameLine)
end

local function draw()
    if not (PARA and ENT) then
        text("set DW12_PARTNER_PARA / DW12_PARTNER_ENTITY (redux_prelude.lua from g3_build.py)")
        return
    end
    local mem = PCSX.getMemPtr()
    local ea = bit.band(ENT, 0x1FFFFF)
    local ptype = mem[ea] + mem[ea + 1] * 256
    local level = DW12_LEVELS and DW12_LEVELS[ptype] or nil
    text(string.format("partner type %d%s%s", ptype, DW12_NAMES and DW12_NAMES[ptype] and (" " .. DW12_NAMES[ptype]) or "",
                       level and string.format("  (level %d)", level) or ""))
    for i, f in ipairs(FIELDS) do
        local a = addr(f[2], f[3])
        local v = rd16(a)
        if imgui.Button("--##" .. i) then wr16(a, math.max(f[5], v - 10 * f[4])) end
        same_line()
        if imgui.Button("-##" .. i) then wr16(a, math.max(f[5], v - f[4])) end
        same_line()
        if imgui.Button("+##" .. i) then wr16(a, math.min(f[6], v + f[4])) end
        same_line()
        if imgui.Button("++##" .. i) then wr16(a, math.min(f[6], v + 10 * f[4])) end
        same_line()
        text(string.format("%-16s %5d%s", f[1], v, f[7] and ("   " .. f[7]) or ""))
    end
    if level and THRESHOLD[level] then
        if imgui.Button(string.format("Evolution check at the next hour (timer -> %d)", THRESHOLD[level])) then
            wr16(addr("para", 86), THRESHOLD[level])
            status = "timer set; the game checks when the clock reaches the next full hour"
        end
    else
        text("(evolution timer button: needs the partner's level from DW12_LEVELS)")
    end
    if imgui.Button("Die of old age now (lifetime -> 0; reborn as a random baby)") then
        wr16(addr("para", 72), 0)
        status = "lifetime 0: the partner dies once you're back in normal control (not in a menu or battle)"
    end
    text(status)
end

local previous = DrawImguiFrame
function DrawImguiFrame()
    if previous then previous() end
    imgui.Begin("dw12 evolution test")
    local ok, err = pcall(draw)
    imgui.End()   -- always paired with Begin, even after an error
    if not ok then
        status = "script error: " .. tostring(err)
        print("dw12: " .. status)
    end
end

print(string.format("dw12: evolution test window loaded (PARTNER_PARA %s, PARTNER_ENTITY %s)",
                    PARA and string.format("0x%08X", PARA) or "?", ENT and string.format("0x%08X", ENT) or "?"))
