/**
 * Element Plus / async-validator 自定义校验器。
 * callback 允许 string | Error，便于与 async-validator 的类型保持兼容。
 */
export type RuleValidator = (
  rule: unknown,
  value: unknown,
  callback: (error?: string | Error) => void,
) => void

interface TextRuleOptions {
  requiredMessage: string
  min?: number
  max?: number
  lengthMessage?: string
  /** 是否去除首尾空白后再校验，默认 true。 */
  trim?: boolean
  /** 是否禁止任何空白字符，默认 false。 */
  rejectWhitespace?: boolean
  whitespaceMessage?: string
  /** 是否允许为空；用于选填字段。 */
  optional?: boolean
  pattern?: RegExp
  patternMessage?: string
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value : value == null ? '' : String(value)
}

export function textRule(options: TextRuleOptions): RuleValidator {
  return (_rule, rawValue, callback) => {
    const original = asText(rawValue)
    const value = options.trim === false ? original : original.trim()

    if (!value) {
      if (options.optional) {
        callback()
        return
      }
      callback(new Error(options.requiredMessage))
      return
    }

    if (options.rejectWhitespace && /\s/.test(value)) {
      callback(new Error(options.whitespaceMessage ?? '不能包含空格'))
      return
    }

    if (
      (options.min !== undefined && value.length < options.min) ||
      (options.max !== undefined && value.length > options.max)
    ) {
      callback(new Error(options.lengthMessage ?? '输入内容长度不符合要求'))
      return
    }

    if (options.pattern && !options.pattern.test(value)) {
      callback(new Error(options.patternMessage ?? '输入内容格式不正确'))
      return
    }

    callback()
  }
}

interface PasswordRuleOptions {
  requiredMessage: string
  min?: number
  max?: number
  lengthMessage?: string
}

/** 密码按原样校验，不自动去除空白。 */
export function passwordRule(options: PasswordRuleOptions): RuleValidator {
  return (_rule, rawValue, callback) => {
    const value = asText(rawValue)
    if (!value) {
      callback(new Error(options.requiredMessage))
      return
    }
    if (
      (options.min !== undefined && value.length < options.min) ||
      (options.max !== undefined && value.length > options.max)
    ) {
      callback(new Error(options.lengthMessage ?? '密码长度不符合要求'))
      return
    }
    callback()
  }
}

/** 确认密码：先判空，再与另一个字段实时比较。 */
export function sameAsRule(
  getOther: () => string,
  options: { requiredMessage: string; mismatchMessage: string },
): RuleValidator {
  return (_rule, rawValue, callback) => {
    const value = asText(rawValue)
    if (!value) {
      callback(new Error(options.requiredMessage))
      return
    }
    if (value !== getOther()) {
      callback(new Error(options.mismatchMessage))
      return
    }
    callback()
  }
}

/** 可选邮箱：为空时通过，填写时校验基本格式。 */
export function optionalEmailRule(message = '请输入有效的邮箱地址'): RuleValidator {
  return (_rule, rawValue, callback) => {
    const value = asText(rawValue).trim()
    if (!value) {
      callback()
      return
    }
    if (value.length > 255 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)) {
      callback(new Error(message))
      return
    }
    callback()
  }
}

export function isValidEmail(value: string): boolean {
  return value.length <= 255 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value)
}

/** 必填邮箱：用于找回密码、重发验证邮件等只接收邮箱的表单。 */
export function emailRule(
  message = '请输入有效的邮箱地址',
  requiredMessage = '请输入邮箱',
): RuleValidator {
  return (_rule, rawValue, callback) => {
    const value = asText(rawValue).trim()
    if (!value) {
      callback(new Error(requiredMessage))
      return
    }
    if (!isValidEmail(value)) {
      callback(new Error(message))
      return
    }
    callback()
  }
}
