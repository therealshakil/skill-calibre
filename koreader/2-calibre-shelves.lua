-- calibre shelves as KOReader collections.
-- Placed by the calibre skill (`calibre_tool.py koreader`); updated each time that runs.
--
-- Reads settings/calibre-shelves.json and turns each shelf into a KOReader collection.
-- It only replaces collections it made itself, plus any of yours with a shelf's exact name.
-- Favourites and your other collections are left alone.
-- It runs once per new shelf list, when KOReader starts.

local DataStorage = require("datastorage")
local lfs = require("libs/libkoreader-lfs")
local logger = require("logger")

local src = DataStorage:getSettingsDir() .. "/calibre-shelves.json"
local stamp = lfs.attributes(src, "modification")
if not stamp or G_reader_settings:readSetting("calibre_shelves_stamp") == stamp then
    return
end

local f = io.open(src, "r")
if not f then return end
local text = f:read("*a")
f:close()

local JSON = require("json")
local ok, data = pcall(JSON.decode, text)
if not ok or type(data) ~= "table" or type(data.shelves) ~= "table" then
    logger.warn("calibre-shelves: couldn't read", src)
    return
end

local ReadCollection = require("readcollection")
ReadCollection:_read()

-- Shelves this patch made last time that calibre no longer has.
for _, name in ipairs(G_reader_settings:readSetting("calibre_shelves_managed") or {}) do
    if data.shelves[name] == nil and ReadCollection.coll[name] then
        ReadCollection:removeCollection(name)
    end
end

local managed = {}
for name, files in pairs(data.shelves) do
    if not ReadCollection.coll[name] then
        ReadCollection:addCollection(name)
    end
    ReadCollection.coll[name] = {}
    for _, file in ipairs(files) do
        if lfs.attributes(file, "mode") == "file" then
            ReadCollection:addItem(file, name)
        end
    end
    table.insert(managed, name)
end

ReadCollection:write()
G_reader_settings:saveSetting("calibre_shelves_managed", managed)
G_reader_settings:saveSetting("calibre_shelves_stamp", stamp)
logger.info("calibre-shelves: applied", #managed, "shelves")
