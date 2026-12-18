const { proxyActivities } = require("@temporalio/workflow");

const { first, second } = proxyActivities({
  startToCloseTimeout: "5 seconds",
  retry: { maximumAttempts: 3, initialInterval: "1 second" }
});

exports.recovery = async () => {
  await first();
  await second();
  return "done";
};
