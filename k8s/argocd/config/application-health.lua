-- Health check for Argo CD Application resources (app-of-apps).
--
-- WHY THIS EXISTS. Sync waves on the child Applications only order anything
-- if the root Application can tell when a child is finished. Argo CD stopped
-- shipping a health check for the Application kind in v1.8, so without this
-- every child counts as Healthy the instant it is created and every wave
-- starts at once - the waves become decoration.
--
-- WHY "Running" IS NOT HEALTHY. db-init is a PostSync hook on the harbourline
-- Application. Its Deployments and StatefulSet go Healthy BEFORE the hook has
-- seeded the database, so health alone would release the next wave too early -
-- the exact race this replaces. A child is only done when its last sync
-- operation, hooks included, has finished.
--
-- Applied to argocd-cm by `make argocd-health` on the kind cluster, and by
-- terraform/kind-bootstrap on a rebuilt one. One file, two consumers.
hs = {}
hs.status = "Progressing"
hs.message = "waiting for the Application to report health"
if obj.status ~= nil and obj.status.health ~= nil then
  hs.status = obj.status.health.status
  if obj.status.health.message ~= nil then
    hs.message = obj.status.health.message
  end
  local op = obj.status.operationState
  if hs.status == "Healthy" and op ~= nil and op.phase == "Running" then
    hs.status = "Progressing"
    hs.message = "sync still running, including hooks"
  end
end
return hs
