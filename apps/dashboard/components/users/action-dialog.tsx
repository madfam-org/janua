'use client'

import { useState } from 'react'
import { Loader2 } from 'lucide-react'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@janua/ui'
import {
  deleteUser,
  reactivateUser,
  sendPasswordResetEmail,
  suspendUser,
  unlockUser,
} from '@/lib/api'
import { displayName, type UserAction, type UserActionType } from './types'

interface ActionCopy {
  title: string
  description: (who: string) => string
  confirm: string
  done: (who: string) => string
  run: (user: UserAction['users'][number]) => Promise<unknown>
  destructive?: boolean
}

const ACTIONS: Record<UserActionType, ActionCopy> = {
  reset_password: {
    title: 'Send a password reset email?',
    description: (who) =>
      `Janua will email ${who} a link to set a new password. The current password works until they use it.`,
    confirm: 'Send email',
    done: (who) => `Password reset email requested for ${who}`,
    run: (user) => sendPasswordResetEmail(user.email),
  },
  suspend: {
    title: 'Suspend user?',
    description: (who) => `${who} will be signed out and can't sign in until you reactivate them.`,
    confirm: 'Suspend',
    done: (who) => `${who} was suspended`,
    run: (user) => suspendUser(user.id),
    destructive: true,
  },
  reactivate: {
    title: 'Reactivate user?',
    description: (who) => `${who} will be able to sign in again.`,
    confirm: 'Reactivate',
    done: (who) => `${who} was reactivated`,
    run: (user) => reactivateUser(user.id),
  },
  unlock: {
    title: 'Unlock account?',
    description: (who) =>
      `${who} is locked after too many failed sign-ins. Unlocking lets them try again now.`,
    confirm: 'Unlock',
    done: (who) => `${who} was unlocked`,
    run: (user) => unlockUser(user.id),
  },
  delete: {
    title: 'Delete user?',
    description: (who) =>
      `${who} will be signed out and can't sign in again. You can't undo this from the dashboard.`,
    confirm: 'Delete',
    done: (who) => `${who} was deleted`,
    run: (user) => deleteUser(user.id),
    destructive: true,
  },
}

const who = (users: UserAction['users']) =>
  users.length === 1 ? displayName(users[0]) : `${users.length} people`

interface ActionDialogProps {
  action: UserAction
  onClose: () => void
  /** Called with what happened once the action has worked for everyone. */
  onDone: (message: string) => void
  /** Called when the action worked for some people but not for all. */
  onPartlyDone?: () => void
}

/** Confirms an action, runs it, and stays open with the reason when it fails. */
export function ActionDialog({ action, onClose, onDone, onPartlyDone }: ActionDialogProps) {
  const copy = ACTIONS[action.type]
  const [remaining, setRemaining] = useState(action.users)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = async () => {
    setRunning(true)
    setError(null)

    const failed: UserAction['users'] = []
    let reason = ''
    for (const user of remaining) {
      try {
        await copy.run(user)
      } catch (err) {
        failed.push(user)
        reason = reason || (err instanceof Error ? err.message : 'Unknown error')
      }
    }

    if (failed.length === 0) {
      onDone(copy.done(who(action.users)))
      return
    }
    if (failed.length < remaining.length) onPartlyDone?.()
    setRemaining(failed)
    setError(`This did not work for ${who(failed)}: ${reason}`)
    setRunning(false)
  }

  return (
    <AlertDialog open onOpenChange={(open) => !open && !running && onClose()}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{copy.title}</AlertDialogTitle>
          <AlertDialogDescription>{copy.description(who(remaining))}</AlertDialogDescription>
        </AlertDialogHeader>
        {error && (
          <p role="alert" className="text-destructive text-sm">
            {error}
          </p>
        )}
        <AlertDialogFooter>
          <AlertDialogCancel disabled={running}>Cancel</AlertDialogCancel>
          <AlertDialogAction
            onClick={(event) => {
              // Keep the dialog open until the API has answered.
              event.preventDefault()
              run()
            }}
            disabled={running}
            className={
              copy.destructive
                ? 'bg-destructive text-destructive-foreground hover:bg-destructive/90'
                : ''
            }
          >
            {running && <Loader2 className="mr-2 size-4 animate-spin" />}
            {error ? 'Try again' : copy.confirm}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
