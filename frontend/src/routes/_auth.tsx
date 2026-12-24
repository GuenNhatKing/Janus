import { createFileRoute, Outlet } from '@tanstack/react-router'

export const Route = createFileRoute('/_auth')({
  component: () => (
    <div className="relative flex min-h-dvh items-center justify-center overflow-hidden bg-canvas px-4 py-10">
      <div className="pointer-events-none absolute -top-40 -left-32 size-[520px] rounded-full bg-brand/15 blur-[120px]" />
      <div className="pointer-events-none absolute -right-32 -bottom-40 size-[460px] rounded-full bg-accent/10 blur-[120px]" />
      <div className="relative z-10 flex w-full justify-center">
        <Outlet />
      </div>
    </div>
  ),
})
