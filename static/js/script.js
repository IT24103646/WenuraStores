document.addEventListener("DOMContentLoaded", () => {

    const scene = document.getElementById("bg3d");

    if (!scene) return;

    scene.innerHTML = `
        <div class="store-3d">
            <div class="store-building">

                <div class="store-roof">
                    WENURA
                </div>

                <div class="store-front">

                    <div class="store-sign">
                        🛒 WENURA STORES
                    </div>

                    <div class="store-door">
                        <span>ENTER</span>
                    </div>

                    <div class="store-window">
                        <span>FRESH</span>
                    </div>

                </div>

            </div>
        </div>
    `;

    const store = document.querySelector(".store-3d");

    store.addEventListener("click", () => {

        const loginCard = document.querySelector(".login-card");

        if (loginCard) {
            loginCard.classList.add("show-login");
        }

    });

});