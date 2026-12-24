'use strict'

const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { randomUUID } = require('node:crypto')
const { pathToFileURL } = require('node:url')
const { parseDocument, isSeq, isMap, stringify } = require(path.join(
  path.dirname(process.execPath), 'resources', 'app.asar', 'dsh', 'node_modules', 'yaml',
))

const presetId = 'preset-wechat-export'

function parsePatch(text) {
  const doc = parseDocument(text, { uniqueKeys: true })
  if (doc.errors.length || (doc.contents !== null && !isSeq(doc.contents))) {
    throw new Error('Desktop cordis.patch.yml is not a valid YAML patch list.')
  }
  return doc
}

function patchWithPreset(text, preset) {
  const doc = parsePatch(text)
  // Replace only the entry created by this installer. Existing overrides and
  // comments stay byte-identical when using the native block-list format.
  const seq = doc.contents
  const owned = seq?.items.filter((item) => {
    if (!isMap(item)) return false
    const entries = item.get('insert', true)
    return isSeq(entries) && entries.items.some((row) => isMap(row) && row.get('id') === presetId)
  }) ?? []
  if (owned.length > 1 || owned.some((item) => item.items.length !== 1 || item.get('insert', true).items.length !== 1)) {
    throw new Error('The WeChat preset is combined with other settings. Desktop configuration was not modified.')
  }
  if (seq?.flow) {
    const row = JSON.stringify(preset)
    if (owned.length) {
      const [start, end] = owned[0].range
      return text.slice(0, start) + row + text.slice(end)
    }
    const closing = seq.range[1] - 1
    const joiner = seq.items.length && !text.slice(0, closing).trimEnd().endsWith(',') ? ', ' : ''
    return text.slice(0, closing) + joiner + row + text.slice(closing)
  }
  const row = stringify([preset]).trimEnd()
  if (owned.length) {
    const [start, end] = owned[0].range
    const line = text.lastIndexOf('\n', start - 1) + 1
    return text.slice(0, line) + row + '\n' + text.slice(end).replace(/^\r?\n/, '')
  }
  const index = seq?.range[1] ?? text.length
  const before = text.slice(0, index)
  const after = text.slice(index)
  return before + (before && !before.endsWith('\n') ? '\n' : '') + row + '\n' + after
}

function install(python) {
  const home = process.env.DSH_HOME?.trim() || path.join(os.homedir(), '.dsh')
  const profile = path.resolve(home, 'profiles', 'desktop')
  const target = path.join(profile, 'cordis.patch.yml')
  if (!fs.existsSync(path.join(profile, 'package.json'))) {
    throw new Error('Open DeepSeek Harness Desktop once to initialize its desktop profile, then run this installer.')
  }

  const [preset] = parsePatch(fs.readFileSync(path.join(__dirname, 'wechat-export.patch.yml'), 'utf8')).toJS()
  const plugins = preset.insert[0].config.plugins
  const bridge = path.join(__dirname, 'bridge.py')
  plugins.find(({ id }) => id === 'skill-filesystem').config.customSkillDirs = [path.join(__dirname, 'skills')]
  Object.assign(plugins.find(({ id }) => id === 'wechat-export-command'), {
    name: pathToFileURL(path.join(__dirname, 'wechat-command.mjs')).href,
    config: { python, bridge },
  })
  Object.assign(plugins.find(({ id }) => id === 'mcp-wechat').config, {
    command: python,
    args: ['-I', '-B', bridge],
    cwd: __dirname,
  })

  const lockPath = path.join(profile, 'lock')
  const lock = fs.openSync(lockPath, 'wx')
  const pending = path.join(profile, '.wechat-export-' + randomUUID() + '.tmp')
  try {
    fs.writeFileSync(lock, String(process.pid))
    const existed = fs.existsSync(target)
    const original = existed ? fs.readFileSync(target, 'utf8') : ''
    const updated = patchWithPreset(original, preset)
    parsePatch(updated)
    if (original !== updated) {
      fs.writeFileSync(pending, updated, { flag: 'wx' })
      if (existed) {
        const backup = target + '.wechat-export-' + randomUUID() + '.bak'
        fs.copyFileSync(target, backup, fs.constants.COPYFILE_EXCL)
        if (fs.readFileSync(backup, 'utf8') !== original || fs.readFileSync(target, 'utf8') !== original) {
          throw new Error('Desktop config changed during installation; retry.')
        }
        console.log('Previous Desktop configuration saved to ' + backup)
      } else if (fs.existsSync(target)) {
        throw new Error('Desktop config changed during installation; retry.')
      }
      fs.renameSync(pending, target)
    }
    console.log('Desktop preset registered. Restart DeepSeek Harness Desktop, then select the WeChat preset in a new chat.')
  } finally {
    fs.closeSync(lock)
    fs.rmSync(lockPath)
    fs.rmSync(pending, { force: true })
  }
}

try {
  install(process.argv[2])
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
