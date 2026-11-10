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

-- Users over their /shared soft limit, one "<uid> block|warn <message>" per line, rewritten hourly by robodojo-storage:
-- block refuses the job, warn lets it through and shows the message.
local QUOTA_LIST = "/etc/slurm/storage_quota"

local function storage_quota(uid)
  local f = io.open(QUOTA_LIST)
  if f == nil then
    return nil
  end
  for line in f:lines() do
    local u, kind, msg = string.match(line, "^(%d+) (%a+) (.*)$")
    if u ~= nil and tonumber(u) == uid then
      f:close()
      return kind, msg
    end
  end
  f:close()
  return nil
end

function slurm_job_submit(job_desc, part_list, submit_uid)
  local kind, msg = storage_quota(submit_uid)
  if kind == "block" then
    slurm.log_user(msg)
    return slurm.ERROR
  elseif kind == "warn" then
    slurm.log_user("警告：" .. msg)
  end
  if job_desc.min_mem_per_node == nil and job_desc.min_mem_per_cpu == nil and not wants_gpu(job_desc) then
    job_desc.min_mem_per_cpu = MEM_PER_CPU
  end
  return slurm.SUCCESS
end

function slurm_job_modify(job_desc, job_rec, part_list, modify_uid)
  return slurm.SUCCESS
end
