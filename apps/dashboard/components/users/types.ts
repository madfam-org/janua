import type { AdminUser } from '@/lib/api'

export type { AdminUser as User, UserStatus } from '@/lib/api'

/** Janua marks people as platform administrators or not; other roles belong to organizations. */
export type UserRole = 'admin' | 'member'

export type UserActionType = 'reset_password' | 'suspend' | 'reactivate' | 'unlock' | 'delete'

/** Something to confirm and then do to one or more people. */
export interface UserAction {
  type: UserActionType
  users: Pick<AdminUser, 'id' | 'email' | 'first_name' | 'last_name'>[]
}

/** The person's name, or their email when Janua has no name. */
export function displayName(user: Pick<AdminUser, 'email' | 'first_name' | 'last_name'>) {
  return [user.first_name, user.last_name].filter(Boolean).join(' ') || user.email
}
