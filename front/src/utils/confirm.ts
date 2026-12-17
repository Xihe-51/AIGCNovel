/**
 * 二次确认弹窗的统一出口。
 *
 * 直接用 ElMessageBox.confirm 时，各处的写法不一致：
 * - 有的把 confirm 和业务放进同一个 try，取消也会被当成失败弹错误提示；
 * - 有的在 catch 里靠 `e === 'cancel'` 字符串判断，漏判 close 就静默吞掉真实错误。
 * 普通确认使用 confirmAction 返回 boolean。取消按钮本身会触发业务操作时，
 * 使用 confirmChoice 区分主动点击取消按钮与关闭弹窗。
 */
import { ElMessageBox } from 'element-plus'
import type { ElMessageBoxOptions } from 'element-plus'

export const DEFAULT_CONFIRM_TITLE = '提示'
export const DEFAULT_CONFIRM_TEXT = '确定'
export const DEFAULT_CANCEL_TEXT = '取消'
export const DEFAULT_DANGER_TEXT = '删除'

export type ConfirmDialogType = NonNullable<ElMessageBoxOptions['type']>

/** 除 type 收窄为具体的四个取值外，其余 ElMessageBox 选项原样透传（customClass / confirmButtonClass 等） */
export interface ConfirmDialogOptions extends Omit<ElMessageBoxOptions, 'type'> {
  /** 弹窗标题，默认「提示」 */
  title?: string
  /** 图标类型，默认 warning */
  type?: ConfirmDialogType
}

async function showConfirm(
  message: string,
  {
    title = DEFAULT_CONFIRM_TITLE,
    confirmButtonText = DEFAULT_CONFIRM_TEXT,
    cancelButtonText = DEFAULT_CANCEL_TEXT,
    type = 'warning',
    ...rest
  }: ConfirmDialogOptions = {}
): Promise<'confirm' | 'cancel' | 'close'> {
  try {
    await ElMessageBox.confirm(message, title, {
      confirmButtonText,
      cancelButtonText,
      type,
      ...rest,
    })
    return 'confirm'
  } catch (reason) {
    // 弹窗异常时也按关闭处理，避免误触发取消按钮对应的操作。
    return reason === 'cancel' ? 'cancel' : 'close'
  }
}

/** 只有明确点击取消按钮才返回 cancel，关闭、Esc 和点击遮罩均返回 close。 */
export function confirmChoice(message: string, options: ConfirmDialogOptions = {}) {
  return showConfirm(message, { ...options, distinguishCancelAndClose: true })
}

/** 普通确认框只在确认时返回 true。 */
export async function confirmAction(
  message: string,
  options: ConfirmDialogOptions = {}
): Promise<boolean> {
  return (await showConfirm(message, options)) === 'confirm'
}

/**
 * 删除类操作的确认框：确认按钮默认是「删除」。
 */
export function confirmDanger(
  message: string,
  options: ConfirmDialogOptions = {}
): Promise<boolean> {
  return confirmAction(message, { confirmButtonText: DEFAULT_DANGER_TEXT, ...options })
}
