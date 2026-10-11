-- PCSX-Redux debug aid: log the partner's animation changes and state-machine variables to a file (DW12_ANIM_LOG); when a playing animation stops advancing, also log the CPU program counter.
-- Needs DW12_PARTNER_ENTITY / DW12_PARTNER_PARA and optional DW12_SYM_* addresses (redux_prelude.lua). Offsets: include/dw/entity.h (Entity 12 B, then EntityAnim).

local LOG = DW12_ANIM_LOG or "anim_log.txt"   -- Lua print() goes to Redux's console, so write a file

local function log(msg)
    local f = io.open(LOG, "a")
    if f then
        f:write(os.date("%H:%M:%S ") .. msg .. "\n")
        f:close()
    end
end

local ENT = DW12_PARTNER_ENTITY
local PARA = DW12_PARTNER_PARA
local S = DW12_SYM or {}
local cur, lo, hi, stuck, lastFrame = nil, 0, 0, 0, nil

local function u8(a) return PCSX.getMemPtr()[bit.band(a, 0x1FFFFF)] end
local function s8(a) local v = u8(a); if v >= 128 then v = v - 256 end; return v end
local function s16(a)
    local m, o = PCSX.getMemPtr(), bit.band(a, 0x1FFFFF)
    local v = m[o] + m[o + 1] * 256
    if v >= 32768 then v = v - 65536 end
    return v
end
local function u32(a)
    local m, o = PCSX.getMemPtr(), bit.band(a, 0x1FFFFF)
    return m[o] + m[o + 1] * 256 + m[o + 2] * 65536 + m[o + 3] * 16777216
end

local function state()
    local parts = {}
    for _, k in ipairs({"PARTNER_STATE", "PARTNER_SUB_STATE", "PARTNER_ANIMATION", "STOP_DISTANCE_TIMER", "EMOTION_ANIM_TIMEOUT"}) do
        if S[k] then parts[#parts + 1] = string.format("%s %d", k, s8(S[k])) end
    end
    if S.CURRENT_FRAME then parts[#parts + 1] = string.format("CURRENT_FRAME %d", s16(S.CURRENT_FRAME)) end
    return table.concat(parts, " ")
end

local function cpu()
    local ok, r = pcall(PCSX.getRegisters)
    if not ok or not r then return "pc ?" end
    local pc = r.pc
    local ra = r.GPR and r.GPR.n and r.GPR.n.ra
    return string.format("pc 0x%08x ra 0x%08x", pc or 0, ra or 0)
end

local function sample()
    if not ENT then return end
    local id, flag, frame, count = u8(ENT + 46), u8(ENT + 48), s16(ENT + 28), s16(ENT + 30)
    local key = id * 256 + bit.band(flag, 1)
    if key ~= cur then
        if cur then
            log(string.format("dw12 anim:   ...anim 0x%02x reached frames %d..%d", math.floor(cur / 256), lo, hi))
        end
        log(string.format("dw12 anim: type %d anim 0x%02x playing %d frame %d/%d loopEnd %d loopCount %d happiness %d | %s",
            u32(ENT), id, bit.band(flag, 1), frame, count, s16(ENT + 40), u8(ENT + 47),
            PARA and s16(PARA + 42) or 0, state()))
        cur, lo, hi, stuck = key, frame, frame, 0
    else
        if frame < lo then lo = frame end
        if frame > hi then hi = frame end
        if bit.band(flag, 1) == 1 and frame == lastFrame then
            stuck = stuck + 1
            if stuck == 120 or (stuck > 120 and stuck % 120 == 0 and stuck <= 1200) then
                log(string.format("dw12 anim: STUCK anim 0x%02x at frame %d/%d loopEnd %d instr 0x%08x | %s | %s",
                    id, frame, count, s16(ENT + 40), u32(ENT + 32), state(), cpu()))
            end
        else
            stuck = 0
        end
    end
    lastFrame = frame
end

local previous = DrawImguiFrame
function DrawImguiFrame()
    if previous then previous() end
    pcall(sample)
end

log("dw12: animation logger loaded (" .. state() .. ")")
