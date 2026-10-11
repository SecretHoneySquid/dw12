-- PCSX-Redux test aid: a small window with buttons that put items into DW1's inventory (mirrors the game's own add-item code).
-- Set DW12_INVENTORY (address of INVENTORY in the running build) and DW12_ITEMS = {{id, "label"}, ...} (or DW12_ITEM) before loading.

local INV = DW12_INVENTORY or 0x8013D474   -- retail address; G1 builds pass their own
local ITEMS = DW12_ITEMS or {{DW12_ITEM or 0x47, "Grey Claws"}}   -- 0x47 = Grey Claws
local status = "ready"

local function give(ITEM)
    local mem = PCSX.getMemPtr()
    local base = bit.band(INV, 0x1FFFFF)
    local size = mem[base + 90]
    if size == 0 or size > 30 then
        status = "inventory not initialised yet (size " .. size .. ") - start or load a game first"
        return
    end
    for i = 0, size - 1 do
        if mem[base + i] == 0xFF then
            local used = {}
            for j = 0, size - 1 do
                local n = mem[base + 60 + j]
                if n ~= 0xFF then used[n] = true end
            end
            local name = 0
            while used[name] do name = name + 1 end
            mem[base + i] = ITEM
            mem[base + 30 + i] = 1
            mem[base + 60 + i] = name
            status = string.format("added item 0x%02X in slot %d", ITEM, i)
            print("dw12: " .. status)
            return
        end
    end
    status = "inventory full - drop or use an item first"
end

local function text(s)
    -- the bindings may expose only one of these (Text is variadic in C)
    if not pcall(imgui.TextUnformatted, s) then pcall(imgui.Text, s) end
end

local previous = DrawImguiFrame   -- keep other dw12 windows (e.g. redux_evo_test.lua) loaded before this one
function DrawImguiFrame()
    if previous then previous() end
    imgui.Begin("dw12 test")
    local ok, err = pcall(function()
        for _, it in ipairs(ITEMS) do
            if imgui.Button(string.format("0x%02X  %s", it[1], it[2])) then
                give(it[1])
            end
        end
        text(status)
    end)
    imgui.End()   -- always paired with Begin, even after an error
    if not ok then
        status = "script error: " .. tostring(err)
        print("dw12: " .. status)
    end
end

print(string.format("dw12: give-item window loaded (INVENTORY 0x%08X, %d items)", INV, #ITEMS))
