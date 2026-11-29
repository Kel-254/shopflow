
document.addEventListener("DOMContentLoaded", function () {
    // Physical count elements
    const countForm = document.getElementById("physicalCountForm");
    const countProduct = document.getElementById("countProduct");
    const countLocation = document.getElementById("countLocation");
    const countPackaging = document.getElementById("countPackaging");
    const countPackagingField = document.getElementById("countPackagingField");
    const physicalCount = document.getElementById("physicalCount");
    const physicalCountLabel = document.getElementById("physicalCountLabel");
    const countBalance = document.getElementById("countBalance");

    // Transfer elements
    const transferForm = document.getElementById("transferForm");
    const transferProduct = document.getElementById("transferProduct");
    const transferPackaging = document.getElementById("transferPackaging");
    const transferPackagingField = document.getElementById("transferPackagingField");
    const transferPackages = document.getElementById("transferPackages");
    const transferQuantityLabel = document.getElementById("transferQuantityLabel");
    const availableStorage = document.getElementById("availableStorage");
    const transferBalance = document.getElementById("transferBalance");

    // Hidden package information
    const packageData = document.querySelector(".ops-package-data");

    function getSelectedProduct(select) {
        return select.options[select.selectedIndex];
    }

    function getProductPackages(productId, targetSelect) {
        targetSelect.innerHTML = '<option value="">Select package size</option>';

        if (!packageData || !productId) return;

        const source = packageData.querySelector(
            `[data-product-packages="${productId}"]`
        );

        if (!source) return;

        Array.from(source.options).forEach(function (option) {
            const copy = document.createElement("option");
            copy.value = option.value;
            copy.textContent = option.textContent.trim();
            copy.dataset.size = option.dataset.size || "";
            targetSelect.appendChild(copy);
        });
    }

    function showBalance(element, product) {
        const storage = Number(product.dataset.storage || 0);
        const shop = Number(product.dataset.shop || 0);
        const total = Number(product.dataset.total || 0);
        const unit = product.dataset.unit || "units";

        element.innerHTML = `
            <div><strong>Storage:</strong> ${storage.toLocaleString()} ${unit}</div>
            <div><strong>Shop:</strong> ${shop.toLocaleString()} ${unit}</div>
            <div><strong>Total:</strong> ${total.toLocaleString()} ${unit}</div>
        `;
    }

    function setupCountForm() {
        if (!countForm) return;

        const product = getSelectedProduct(countProduct);

        if (!product || !product.value) {
            countPackagingField.hidden = false;
            countBalance.textContent =
                "Select a product to view its stock balances.";
            return;
        }

        const type = (product.dataset.type || "general").toLowerCase();
        const unit = product.dataset.unit || "units";

        countForm.action = product.dataset.countUrl || "#";

        getProductPackages(product.value, countPackaging);

        if (type === "general") {
            countPackagingField.hidden = true;
            countPackaging.required = false;
            physicalCountLabel.textContent = "Number of Pieces";
        } else {
            countPackagingField.hidden = false;
            countPackaging.required = true;
            physicalCountLabel.textContent = "Number of Packages";
        }

        const shopOption = countLocation.querySelector(
            'option[value="shop"]'
        );

        if (type === "feed") {
            shopOption.disabled = true;
            countLocation.value = "storage";
        } else {
            shopOption.disabled = false;
        }

        showBalance(countBalance, product);

        if (type === "general") {
            countBalance.innerHTML +=
                "<div>Physical count will be recorded in pieces.</div>";
        } else {
            countBalance.innerHTML +=
                "<div>Select the package size before recording the count.</div>";
        }
    }

    function setupTransferForm() {
        if (!transferForm) return;

        const product = getSelectedProduct(transferProduct);

        if (!product || !product.value) {
            availableStorage.textContent = "Select a product";
            transferBalance.textContent =
                "Select a product to view its stock balances.";
            return;
        }

        const type = (product.dataset.type || "general").toLowerCase();
        const unit = product.dataset.unit || "units";
        const storage = Number(product.dataset.storage || 0);

        transferForm.action = product.dataset.transferUrl || "#";

        getProductPackages(product.value, transferPackaging);

        if (type === "general") {
            transferPackagingField.hidden = true;
            transferPackaging.required = false;
            transferQuantityLabel.textContent = "Number of Pieces";
        } else {
            transferPackagingField.hidden = false;
            transferPackaging.required = true;
            transferQuantityLabel.textContent = "Number of Packages";
        }

        availableStorage.textContent =
            `${storage.toLocaleString()} ${unit} available in Storage`;

        showBalance(transferBalance, product);

        if (type === "general") {
            transferBalance.innerHTML +=
                "<div>Transfers will be recorded in individual pieces.</div>";
        } else {
            transferBalance.innerHTML +=
                "<div>Select a package size to calculate the transfer quantity.</div>";
        }
    }

    function updateTransferPreview() {
        const product = getSelectedProduct(transferProduct);

        if (!product || !product.value) return;

        const packages = Number(transferPackages.value || 0);
        const type = (product.dataset.type || "general").toLowerCase();
        const unit = product.dataset.unit || "units";
        let packageSize = 1;

        if (type !== "general") {
            const selected = getSelectedProduct(transferPackaging);
            packageSize = Number(selected?.dataset.size || 0);
        }

        if (packages <= 0 || packageSize <= 0) {
            setupTransferForm();
            return;
        }

        const quantity = packages * packageSize;

        transferBalance.innerHTML = `
            <div><strong>Quantity to transfer:</strong>
            ${quantity.toLocaleString()} ${unit}</div>
            <div>From Storage to Shop</div>
        `;
    }

    // Event listeners
    if (countProduct) {
        countProduct.addEventListener("change", setupCountForm);
    }

    if (countLocation) {
        countLocation.addEventListener("change", setupCountForm);
    }

    if (transferProduct) {
        transferProduct.addEventListener("change", setupTransferForm);
    }

    if (transferPackaging) {
        transferPackaging.addEventListener("change", updateTransferPreview);
    }

    if (transferPackages) {
        transferPackages.addEventListener("input", updateTransferPreview);
    }

    // Initial setup
    setupCountForm();
    setupTransferForm();
});
