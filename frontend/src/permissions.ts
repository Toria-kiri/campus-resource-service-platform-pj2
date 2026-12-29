export type Permissions = {
  permissions: string[]
  roomScopes: string[]
  permissionRooms?: Record<string, string[]>
}

export function allowedIn(context: Permissions | undefined, room: string, ...actions: string[]) {
  return actions.some(
    (action) =>
      context?.permissions.includes(action) &&
      (
        context.permissionRooms?.[action] ?? (context.permissionRooms ? [] : context.roomScopes)
      ).includes(room),
  )
}
