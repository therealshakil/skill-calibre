-- calibre shelves as KOReader collections.
-- Placed by the calibre skill (`calibre_tool.py koreader`).
--
-- Each USB sync, calibre rewrites metadata.calibre at the top of the Kobo's storage,
-- with every book's shelf column in it. When that file changes, this turns each shelf
-- into a KOReader collection, so Send to device is the only step.
-- It only replaces collections it made itself, plus any of yours with a shelf's exact name.
-- Favourites and your other collections are left alone.

local DataStorage = require("datastorage")
local lfs = require("libs/libkoreader-lfs")
local logger = require("logger")
local rapidjson = require("rapidjson")

local ROOT = "/mnt/onboard"
local metadata = ROOT .. "/metadata.calibre"

-- Which calibre columns become collections; written by the skill, with a sensible default.
local columns = { "#collection", "#reading" }
local conf = rapidjson.load(DataStorage:getSettingsDir() .. "/calibre-shelves.json")
if type(conf) == "table" and type(conf.columns) == "table" then
    columns = conf.columns
end

local stamp = lfs.attributes(metadata, "modification")
if not stamp or G_reader_settings:readSetting("calibre_shelves_stamp") == stamp then
    return
end

local books, err = rapidjson.load(metadata)
if type(books) ~= "table" then
    logger.warn("calibre-shelves: couldn't read", metadata, err)
    return
end

local function str(v) return type(v) == "string" and v:lower() or "" end

-- shelf name -> list of { sort key, path }
local shelves = {}
local function add(name, key, path)
    if type(name) ~= "string" or name == "" then return end
    shelves[name] = shelves[name] or {}
    table.insert(shelves[name], { key, path })
end
for _, book in ipairs(books) do
    local um = type(book.user_metadata) == "table" and book.user_metadata or {}
    if type(book.lpath) == "string" then
        local path = ROOT .. "/" .. book.lpath
        local key = str(book.author_sort) .. "\0" .. (str(book.title_sort) ~= "" and str(book.title_sort) or str(book.title))
        for _, col in ipairs(columns) do
            local v = type(um[col]) == "table" and um[col]["#value#"]
            if type(v) == "table" then
                for _, name in ipairs(v) do add(name, key, path) end
            else
                add(v, key, path)
            end
        end
    end
end

local ReadCollection = require("readcollection")
ReadCollection:_read()

-- Shelves this patch made last time that calibre no longer has.
for _, name in ipairs(G_reader_settings:readSetting("calibre_shelves_managed") or {}) do
    if shelves[name] == nil and ReadCollection.coll[name] then
        ReadCollection:removeCollection(name)
    end
end

local managed = {}
for name, items in pairs(shelves) do
    table.sort(items, function(a, b) return a[1] < b[1] end)
    if not ReadCollection.coll[name] then
        ReadCollection:addCollection(name)
    end
    ReadCollection.coll[name] = {}
    for _, item in ipairs(items) do
        if lfs.attributes(item[2], "mode") == "file" then
            ReadCollection:addItem(item[2], name)
        end
    end
    table.insert(managed, name)
end

ReadCollection:write()
G_reader_settings:saveSetting("calibre_shelves_managed", managed)
G_reader_settings:saveSetting("calibre_shelves_stamp", stamp)
logger.info("calibre-shelves: applied", #managed, "shelves")
