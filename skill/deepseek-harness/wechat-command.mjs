import { spawn } from 'node:child_process'

export const name = 'wechat-export-command'
export const inject = ['commands']

const operations = new Set(['chat', 'contacts', 'archives'])

export function apply(ctx, config) {
  ctx.commands.register({
    name: 'wechat-export',
    description: '直接打开本地微信导出窗口',
    input: { hint: '[导出「群名」从 12.1 23:00 到现在的所有文件]' },
    recordInput: false,
    handler: ({ rawInput = '' }) => {
      const input = rawInput.trim()
      const request = /^(?:请(?:帮我)?)?导出/.test(input)
      const operation = request ? 'chat' : input || 'chat'
      if (!operations.has(operation) || Buffer.byteLength(input, 'utf8') > 2048 || /[\r\n]/.test(input)) {
        return { kind: 'error', text: '可用 /wechat-export 导出「群名」从 12.1 23:00 到现在的所有文件，或直接输入 /wechat-export。' }
      }
      return new Promise((resolve) => {
        const failed = { kind: 'error', text: '无法打开本地窗口。可以运行安装目录里的 open-export.cmd。' }
        const args = ['-I', '-B', config.bridge, '--open', operation]
        if (request) args.push('--request-stdin')
        const child = spawn(config.python, args, {
          stdio: [request ? 'pipe' : 'ignore', 'ignore', 'ignore'],
          windowsHide: true,
        })
        child.once('error', () => resolve(failed))
        if (child.stdin) {
          child.stdin.once('error', () => resolve(failed))
          child.stdin.end(input, 'utf8')
        }
        child.once('close', (code) => resolve(code === 0
          ? { kind: 'success', text: '已请求打开本地导出窗口。请在窗口里选择和确认导出范围。' }
          : failed))
      })
    },
  })
}
