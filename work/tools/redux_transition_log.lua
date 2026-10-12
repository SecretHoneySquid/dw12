-- PCSX-Redux aid (G7): times every walking screen change (Tamer state 5) and appends one line per change to DW12_TRANSITION_LOG; a "dw12 transitions" window toggles the G7 wipe against the original fades.
-- Original: sub-state 1 = fade-out (load on its last tick), 2 = fade-in. Wipe: 1 = wipe out, 2 = hold (load on the next tick), 3 = wipe in. Host frames are 60/s.
-- Needs DW12_SYM.TAMER_STATE / TAMER_SUB_STATE / FADE_OUT_CURRENT / CURRENT_SCREEN, optional DW12_WIPE_ENABLED (redux_prelude.lua).

local LOG = DW12_TRANSITION_LOG or "transition_log.txt"
local S = DW12_SYM or {}
local frame, phase, from, wipe = 0, "idle", nil, false
local t = {}

local function u8(a) return PCSX.getMemPtr()[bit.band(a, 0x1FFFFF)] end
local function s8(a) local v = u8(a); if v >= 128 then v = v - 256 end; return v end
local function s16(a)
    local m, o = PCSX.getMemPtr(), bit.band(a, 0x1FFFFF)
    local v = m[o] + m[o + 1] * 256
    if v >= 32768 then v = v - 65536 end
    return v
end

local function log(msg)
    local f = io.open(LOG, "a")
    if f then
        f:write(os.date("%H:%M:%S ") .. msg .. "\n")
        f:close()
    end
end

local function sample()
    if not (S.TAMER_STATE and S.TAMER_SUB_STATE and S.CURRENT_SCREEN) then return end
    frame = frame + 1
    local state, sub = s8(S.TAMER_STATE), s8(S.TAMER_SUB_STATE)
    if phase == "idle" then
        if state == 5 then
            phase, from, t = "run", u8(S.CURRENT_SCREEN), {start = frame}
            wipe = S.DW12_WIPE_ENABLED ~= nil and u8(S.DW12_WIPE_ENABLED) ~= 0
        end
        return
    end
    if wipe then
        if sub == 2 and not t.hold then t.hold = frame end        -- screen fully covered
        if sub == 3 and not t.loaded then t.loaded = frame end    -- changeMap returned
    else
        if S.FADE_OUT_CURRENT and s16(S.FADE_OUT_CURRENT) >= 20 and not t.hold then t.hold = frame end
        if sub == 2 and not t.loaded then t.loaded = frame end
    end
    if state ~= 5 then
        local done = frame
        if t.hold and t.loaded then
            log(string.format("%s screen %3d -> %3d: out %3d, load %3d, in %3d, total %3d host frames (%.2f s; load %.2f s)",
                wipe and "WIPE" or "FADE", from, u8(S.CURRENT_SCREEN), t.hold - t.start, t.loaded - t.hold,
                done - t.loaded, done - t.start, (done - t.start) / 60, (t.loaded - t.hold) / 60))
        else
            log(string.format("%s screen %3d -> %3d: incomplete change (%d host frames)", wipe and "WIPE" or "FADE",
                from, u8(S.CURRENT_SCREEN), done - t.start))
        end
        phase = "idle"
    end
end

-- load profile (DW12_PROF, VSync counts at each step of changeMap; see g7_patch_sources.py): logged once the
-- new screen's tile file is read, for any screen change (walking, doors, scripts)
local lastProf = nil
local function s32(a)
    local m, o = PCSX.getMemPtr(), bit.band(a, 0x1FFFFF)
    local v = m[o] + m[o + 1] * 256 + m[o + 2] * 65536 + m[o + 3] * 16777216
    if v >= 2147483648 then v = v - 4294967296 end
    return v
end

local function profile()
    if not S.DW12_PROF then return end
    local p = {}
    for i = 0, 7 do p[i] = s32(S.DW12_PROF + 4 * i) end
    if lastProf == nil then lastProf = p[0]; return end
    if p[0] == lastProf or p[6] < p[0] then return end
    lastProf = p[0]
    pendingDump = {base = p[0], at = frame + 240}   -- list the change's CD reads ~4 s later (scripts read after the tiles)
    local function d(a, b) return string.format("%5.2f", (b - a) / 60) end
    log(string.format("LOAD into screen %3d (s): unload+script %s | .MAP read %s | setup+entities+NPC models %s | sounds %s | "
        .. "until .TFS %s | .TFS read %s | total to tiles %s%s",
        u8(S.CURRENT_SCREEN), d(p[0], p[1]), d(p[1], p[2]), d(p[2], p[3]), d(p[3], p[4]), d(p[4], p[5]), d(p[5], p[6]),
        d(p[0], p[6]), p[7] >= p[6] and (" | changeMap total " .. d(p[0], p[7])) or ""))
end

-- every CD read of the change (DW12_READS ring buffer: name[16], start, end as VSync counts; g7_patch_sources.py)
pendingDump = nil
local function dumpReads()
    if not (pendingDump and S.DW12_READS and S.DW12_READ_COUNT) or frame < pendingDump.at then return end
    local base, count = pendingDump.base, s32(S.DW12_READ_COUNT)
    pendingDump = nil
    local rows, total = {}, 0
    for k = math.max(1, count - 32), count - 1 do
        local a = S.DW12_READS + 24 * (k % 32)
        local name = ""
        for i = 0, 15 do
            local c = u8(a + i)
            if c == 0 then break end
            name = name .. string.char(c)
        end
        local st, en = s32(a + 16), s32(a + 20)
        if st >= base - 60 then
            rows[#rows + 1] = string.format("    +%5.2f s  %-14s %5.2f s", (st - base) / 60, name, (en - st) / 60)
            total = total + (en - st)
        end
    end
    log(string.format("  CD reads of this change (start relative to changeMap, duration): %d reads, %.2f s reading",
        #rows, total / 60))
    for _, r in ipairs(rows) do log(r) end
end

local function window()
    if not S.DW12_WIPE_ENABLED then return end
    imgui.Begin("dw12 transitions")
    local on = u8(S.DW12_WIPE_ENABLED) ~= 0
    local ok, changed, value = pcall(imgui.Checkbox, "Wipe transitions (off = original fades)", on)
    if ok and changed then PCSX.getMemPtr()[bit.band(S.DW12_WIPE_ENABLED, 0x1FFFFF)] = value and 1 or 0 end
    imgui.End()   -- always paired with Begin
end

local previous = DrawImguiFrame
function DrawImguiFrame()
    if previous then previous() end
    pcall(sample)
    pcall(profile)
    pcall(dumpReads)
    pcall(window)
end

log("dw12: transition logger loaded")
