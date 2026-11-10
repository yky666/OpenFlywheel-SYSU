-- slurmctld job_submit plugin (JobSubmitPlugins=lua). DefMemPerGPU only covers jobs that ask for GPUs and cannot be
-- combined with DefMemPerCPU, so a CPU-only job without --mem got the whole node's memory: it waited for an empty
-- node and then kept that node's 8 GPUs from everyone. Give such jobs the GPU jobs' ratio, 160000 MB per 30 CPUs.
local MEM_PER_CPU = 5333

local function wants_gpu(job)
  for _, f in ipairs({ "tres_per_node", "tres_per_job", "tres_per_task", "tres_per_socket" }) do
    local v = job[f]
    if v ~= nil and string.find(v, "gpu", 1, true) then
      return true
    end
  end
  return false
end

-- Users over their /shared quota, one "<uid> <message>" per line, rewritten hourly by robodojo-storage.
local BLOCKED = "/etc/slurm/storage_blocked"

local function storage_block(uid)
  local f = io.open(BLOCKED)
  if f == nil then
    return nil
  end
  for line in f:lines() do
    local u, msg = string.match(line, "^(%d+) (.*)$")
    if u ~= nil and tonumber(u) == uid then
      f:close()
      return msg
    end
  end
  f:close()
  return nil
end

function slurm_job_submit(job_desc, part_list, submit_uid)
  local blocked = storage_block(submit_uid)
  if blocked ~= nil then
    slurm.log_user(blocked)
    return slurm.ERROR
  end
  if job_desc.min_mem_per_node == nil and job_desc.min_mem_per_cpu == nil and not wants_gpu(job_desc) then
    job_desc.min_mem_per_cpu = MEM_PER_CPU
  end
  return slurm.SUCCESS
end

function slurm_job_modify(job_desc, job_rec, part_list, modify_uid)
  return slurm.SUCCESS
end
