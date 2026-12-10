'use strict'
// Operator-selected cloud comparison rates in USD per million tokens.
const tokenPricing = Object.freeze({
  currency: 'USD', unit: 1000000, inputRate: 2.50, outputRate: 12.50,
})
function estimateTokenCost(usage, pricing) {
  if (!usage || usage.state === 'unavailable' || !usage.counts) return null
  const { input, output } = usage.counts
  if (![input, output].every(n => typeof n === 'number' && Number.isFinite(n) && n >= 0)) return null
  const { inputRate, outputRate } = pricing
  return { usd: (input * inputRate + output * outputRate) / pricing.unit, inputRate, outputRate, partial: usage.state !== 'exact' }
}
// Cumulative cloud spend must be normalized by the matching token epoch.
// This is total projected payback duration, not days remaining.
function estimateDaysToROI(cloudEstimate, { startedAt, asOf, systemPrice = 200000 } = {}) {
  const start = Date.parse(startedAt), end = Date.parse(asOf)
  const usd = cloudEstimate?.usd
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start ||
      !Number.isFinite(usd) || usd <= 0 || !Number.isFinite(systemPrice) || systemPrice <= 0) return null
  const elapsedDays = (end - start) / 86400000
  const dailyCloudCost = usd / elapsedDays
  const days = systemPrice / dailyCloudCost
  if (!Number.isFinite(days) || days <= 0 || !Number.isFinite(dailyCloudCost)) return null
  return { days, dailyCloudCost, systemPrice, elapsedDays, partial: Boolean(cloudEstimate.partial) }
}
module.exports = { tokenPricing, estimateTokenCost, estimateDaysToROI }
